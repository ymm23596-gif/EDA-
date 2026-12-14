"""生成可移植 C11 BSP。平台层由目标 SDK 实现，不提供伪成功桩。"""

import json
import os
import shutil
import subprocess
from pathlib import Path

from m02 import ROOT
from m10 import file_digest
from m16_bsp import TARGETS, check


def code(model):
    clock = model["clock"]
    light = model["level"] == "L1"
    h = [
        "#ifndef EDA_BSP_H",
        "#define EDA_BSP_H",
        f'#define BSP_CONTRACT "{model["contract_id"]}"',
        "typedef struct {",
        "    const char *instance, *dma, *irq;",
        "    unsigned bus_hz, rate, initial;",
        "} bsp_device;",
        "int port_clock(const char *source, unsigned input, unsigned mul, unsigned div, unsigned hz);",
        "int port_mux(const char *pad, const char *function, const char *af, unsigned initial);",
        "int port_start(const bsp_device *device);",
        "int bsp_init(void);",
    ]
    c = ['#include "bsp.h"', ""]
    init = [
        f'    if (port_clock("{clock["source"]}", {clock["input_hz"]}u, {clock["mul"]}u, {clock["div"]}u, {clock["hz"]}u)) return -1;'
    ]
    hooks = set()
    for name, d in model["devices"].items():
        kind = d["kind"]
        if light and (kind != "GPIO" or "OUT" not in d["pins"]):
            continue
        dev = "dev_" + name
        c.append(
            f'static const bsp_device {dev} = {{"{d["instance"]}", "{d.get("dma", "")}", "{d.get("irq", "")}", {d["bus_hz"]}u, {d["rate"]}u, {d["initial"]}u}};'
        )
        for role, p in d["pins"].items():
            if light and role != "OUT":
                continue
            init.append(
                f'    if (port_mux("{p["pad"]}", "{p["function"]}", "{p["af"]}", {d["initial"]}u)) return -2;'
            )
        init.append(f"    if (port_start(&{dev})) return -3;")
        if light:
            continue
        methods = {
            "ADC": [("sample", "unsigned *value", "value")],
            "GPIO": [("write", "unsigned level", "level")]
            if "OUT" in d["pins"]
            else [],
            "UART": [],
            "SPI": [
                (
                    "transfer",
                    "const unsigned char *tx, unsigned char *rx, unsigned count",
                    "tx, rx, count",
                )
            ],
            "I2C": [
                (
                    "transfer",
                    "unsigned address, const unsigned char *tx, unsigned tx_len, unsigned char *rx, unsigned rx_len",
                    "address, tx, tx_len, rx, rx_len",
                )
            ],
        }[kind]
        if kind == "GPIO" and "IN" in d["pins"]:
            methods.append(("read", "unsigned *level", "level"))
        if kind == "UART":
            if "TX" in d["pins"]:
                methods.append(
                    ("send", "const unsigned char *data, unsigned count", "data, count")
                )
            if "RX" in d["pins"]:
                methods.append(
                    ("receive", "unsigned char *data, unsigned count", "data, count")
                )
        for method, params, args in methods:
            hook = "port_" + kind.lower() + "_" + method
            if hook not in hooks:
                h.append(f"int {hook}(const bsp_device *device, {params});")
                hooks.add(hook)
            signature = f"int bsp_{name}_{method}({params})"
            h.append(signature + ";")
            c.extend([signature + " {", f"    return {hook}(&{dev}, {args});", "}", ""])
    c += ["int bsp_init(void) {", *init, "    return 0;", "}"]
    return {"bsp.h": "\n".join(h + ["#endif", ""]), "bsp.c": "\n".join(c) + "\n"}


def documents(model, changes):
    def cell(x):
        return json.dumps(x, ensure_ascii=False, sort_keys=True).replace("|", "&#124;")

    rows = [
        "# 引脚复用表",
        "",
        model["mpn"] + " · " + model["source"],
        "",
        "| 脚号 | 焊盘 | 网络 | 手册功能及 AF | 契约选择 |",
        "|---|---|---|---|---|",
    ]
    for r in model["rows"]:
        rows.append(
            "| "
            + " | ".join(cell(r[k]) for k in ("pin", "pad", "net", "af", "selected"))
            + " |"
        )
    result = {"PinMux.md": "\n".join(rows) + "\n"}
    if model["level"] != "L1":
        lines = [
            "# 迁移差异与验证清单",
            "",
            "| 项目 | 原配置 | 新配置 |",
            "|---|---|---|",
        ]
        lines.extend(
            "| "
            + " | ".join(cell(change[k]) for k in ("item", "before", "after"))
            + " |"
            for change in changes
        )
        if not changes:
            lines.append("| 无基线或无变更 | — | — |")
        lines += [
            "",
            "- [ ] 核对启动电平、调试口和硬件版本读数",
            "- [ ] 适配平台层，复核链接脚本和向量表，编译并核对镜像摘要",
            "- [ ] 核实目标板后烧录、校验并回读时钟",
        ]
        for name, d in model["devices"].items():
            test = {
                "UART": "通信回环",
                "SPI": "通信回环",
                "I2C": "从机应答和读写回环",
                "ADC": "已知输入采样",
                "GPIO": "输入输出电平",
            }[d["kind"]]
            lines.append(
                f"- [ ] {name} · {test}，核对 {d['bus_hz']} Hz 总线、DMA {d.get('dma', '无')}、中断 {d.get('irq', '无')}"
            )
        result["Migration.md"] = "\n".join(lines) + "\n"
    return result


def compile_object(folder, cpu):
    local = ROOT / ".local"
    zig = local / "zig-windows-x86_64-0.13.0/zig.exe"
    compiler = str(zig) if zig.is_file() else shutil.which("zig")
    if not compiler:
        return {"status": "未找到 Zig，未编译"}
    target, arch = TARGETS[cpu]
    env = {
        **os.environ,
        "TEMP": str(local),
        "TMP": str(local),
        "TMPDIR": str(local),
        "ZIG_GLOBAL_CACHE_DIR": str(local / "zig-cache"),
        "ZIG_LOCAL_CACHE_DIR": str(local / "zig-local"),
    }
    version = (
        subprocess.run(
            [compiler, "version"], check=True, capture_output=True, timeout=20, env=env
        )
        .stdout.decode()
        .strip()
    )
    flags = [
        "cc",
        "-target",
        target,
        "-mcpu=" + arch,
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-ffreestanding",
        "-c",
        "bsp.c",
        "-o",
        "bsp.o",
    ]
    p = subprocess.run(
        [compiler, *flags],
        cwd=folder,
        env=env,
        capture_output=True,
        timeout=90,
        check=False,
    )
    if p.returncode:
        raise ValueError("交叉编译失败 " + p.stderr.decode(errors="replace")[-500:])
    obj = Path(folder) / "bsp.o"
    header = obj.read_bytes()[:20]
    check(
        header[:4] == b"\x7fELF"
        and int.from_bytes(header[18:20], "little")
        == (243 if cpu == "rv32imac" else 40),
        "目标文件架构不符",
    )
    return {
        "status": "已编译目标文件，未链接",
        "tool": "Zig " + version,
        "flags": flags,
        "sha256": file_digest(obj),
    }
