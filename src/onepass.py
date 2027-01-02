"""本地评审构建。只解释白名单参数，不运行模型提供的代码。"""

import argparse
from collections import defaultdict
import csv
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
from uuid import uuid4

import circuit_pack
import manual_blocks
from review_copy import workspace, plain

ROOT = Path(__file__).resolve().parents[1]
MCU = {"C8T6": "STM32F103C8T6", "ZET6": "STM32F103ZET6", "ESP32": "ESP32-WROOM-32E-N4"}
BOARD = {"C8T6": (65, 45, 300), "ZET6": (105, 94, 300), "ESP32": (65, 40, 600)}
CHIPS = r"STM32F103C8T6|STM32F103ZET6|C8T6|ZET6|ESP32-WROOM-32E-N4|ESP32"
CAPS = {"U2": ("C150746", 300), "ESP": ("C51118", 600)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)


def read(path):
    plain(path)
    return json.loads(path.read_text("utf8"))


def base():
    root = workspace(ROOT) / "builds"
    root.mkdir(exist_ok=True)
    plain(root)
    return root


def current(job):
    if not re.fullmatch("[0-9a-f]{16}", job):
        raise ValueError("任务编号无效")
    home = base() / job
    plain(home)
    head = read(home / "current.json")
    if not re.fullmatch("[0-9a-f]{16}", head["version"]):
        raise ValueError("版本无效")
    d = home / head["version"]
    plain(d)
    manifest = d / "manifest.json"
    doc = read(manifest)
    if head["digest"] != digest(manifest.read_bytes()):
        raise ValueError("版本记录被改动")
    for name, h in doc["files"].items():
        file = d / name
        if (
            not file.is_relative_to(d)
            or file.resolve() != file
            or digest(file.read_bytes()) != h
        ):
            raise ValueError("文件已变化，请保留现场")
    return home, head, doc


def parse(text, prior=None, photo=False):
    s = text.strip().upper()
    if s.startswith("艺板线稿") and len(s) <= 16000 and not photo and not prior:
        from artwork_board import vectors

        lines = vectors(json.loads(s[4:]))
        return dict(
            kind="art",
            theme="vector",
            strokes=lines,
            outline=f"80 × 50 mm，{len(lines)} 段模型线稿，仅顶层丝印",
        )
    if not 0 < len(s) <= 512 or re.search(
        r"烧录|支付|下单|覆盖|删除|上传|执行脚本|[<>{};$]", s
    ):
        raise ValueError("仅允许本地评审任务，不执行外部操作")
    if photo or re.search("金字塔|行星|土星|艺板", s):
        if prior or re.search(CHIPS + r"|电机|快充|电路|电池|供电|走线", s):
            raise ValueError("请将艺板和带电设计分开")
        theme = (
            "photo"
            if photo
            else "giza"
            if "金字塔" in s
            else "orbit"
            if re.search("土星|行星", s)
            else None
        )
        if not theme:
            raise ValueError("未知主题，请提供参考图片")
        return dict(kind="art", theme=theme, outline="80 × 50 mm，顶层丝印，无电路")
    if prior and prior["kind"] != "board":
        raise ValueError("请另建任务")
    old = prior or {}
    draft = {}

    def extract(pattern, key, convert):
        nonlocal s
        matches = re.findall(pattern, s)
        if len(matches) > 1:
            raise ValueError("同一参数有多个值 " + key)
        if matches:
            draft[key] = convert(matches[0])
            s = re.sub(pattern, " ", s)

    def units(value):
        number, unit = value
        m = Decimal(number) * (1000 if unit in ("A", "安", "秒", "S") else 1)
        if not 0 < m <= 100000 or m != int(m):
            raise ValueError("电流和时间需为正整数 mA 或 ms")
        return int(m)

    extract(r"(\d+(?:\.\d+)?)\s*(MA|毫安|A(?![A-Z])|安)", "ma", units)
    if not prior and re.search("电机|DRV8833|快充|STUSB4500|PD取电", s):
        kinds = [
            k
            for k, p in [("motor", "电机|DRV8833"), ("pd", "快充|STUSB4500|PD取电")]
            if re.search(p, s)
        ]
        if len(kinds) != 1:
            raise ValueError("请分别核对两个片段")
        return dict(
            kind="reference", card=manual_blocks.select(kinds[0], draft.get("ma"))
        )
    extract(r"(\d+(?:\.\d+)?)\s*(MS|毫秒|秒|S(?![A-Z]))", "ms", units)
    extract(r"(\d+)\s*(?:块|套)", "quantity", int)
    extract(r"(\d+)\s*轮", "rounds", int)
    extract(
        r"(" + CHIPS + r")",
        "chip",
        lambda x: "ESP32" if x.startswith("ESP") else x[-4:],
    )
    if prior and "chip" in draft and draft["chip"] != old["chip"]:
        raise ValueError("换芯片先生成换型提案")
    if re.search("按键|按钮", s):
        if "ms" in draft or "闪" in s:
            raise ValueError("按下点亮和定时闪烁请选择一种")
        draft["logic"] = "button"
    elif "闪" in s or "ms" in draft:
        draft["logic"] = "blink"
    if "多轮" in s or "自动布线" in s:
        draft.setdefault("rounds", 3)
    wifi = bool(re.search("无线|WI-?FI|蓝牙", s))
    if (
        not prior
        and "chip" not in draft
        and not re.search("开发板|闪灯|按键|闪烁|无线|WI-?FI|蓝牙", s)
    ):
        raise ValueError("缺少可识别的板型或功能")
    chip = draft.get("chip", old.get("chip", "ESP32" if wifi else "C8T6"))
    if (wifi and chip != "ESP32") or ("SWD" in s and chip == "ESP32"):
        raise ValueError("接口与板型不符")
    rest = re.sub(
        r"USB[- ]?C|TYPE[- ]?C|WI-?FI|LED|GPIO|SWD|3\.3V|5V|STM32(?![A-Z0-9])|PCB|AI",
        "",
        s,
    )
    words = (
        "我想让你 帮我 请 给我 设计 画 制作 做 生成 一块 一套 一个 个 一张 需要 带 有 的 和 与 含 使用 用 支持 "
        "开发板 板子 小板 主控 供电 稳压 串口 按键 按钮 控制 点亮 亮灯 灯 亮 闪烁 闪灯 闪亮 闪一次 闪动 闪光 "
        "用户 指示 无线 蓝牙 接口 引出 四层 仅 基础 通用 每 翻转 切换 一次 间隔 改成 调成 改为 改 把 为 "
        "负载 要求 输出 电流 总 采购 数量 自动 多轮 布局 布线 优化 原理图 固件 试跑 功能 逻辑 清单"
    ).split()
    for word in sorted(words, key=len, reverse=True):
        rest = rest.replace(word, "")
    if re.sub(r"[\s。，、,.！：:]+", "", rest):
        raise ValueError("存在未核实型号、参数或需求，转助手拆解，未生成工程")
    spec = {
        "kind": "board",
        "chip": chip,
        "logic": "blink",
        "ms": 500,
        "quantity": 1,
        "ma": None,
        "rounds": 0,
        **old,
        **draft,
    }
    if prior and not draft:
        raise ValueError("未识别修改内容")
    if spec["ma"] is not None:
        manual_blocks.require_capacity(spec["ma"], BOARD[chip][2])
    if (
        not 10 <= spec["ms"] <= 60000
        or not 1 <= spec["quantity"] <= 1000
        or not 0 <= spec["rounds"] <= 8
    ):
        raise ValueError("翻转间隔 10–60000 ms，数量 1–1000，优化 0–8 轮")
    return spec


def parts_for(chip):
    controlled = {
        "C8T6": "ecc2ce55b97e7248957e9c3e16cf6668af66083abb4ef8f6ef11dfd116681a95",
        "ZET6": "06d99984ae97ddc1c9521bb4ff625ea484201b695b6aacc845ba6c8fb292eeb0",
        "ESP32": "4f24fa45281b3fd857c84c1569ff73646fd1f0e8f14cdb3ba830d442deedc1a8",
    }
    if chip not in controlled:
        raise ValueError("未收录板型")
    if chip == "ESP32":
        from esp32.design import circuit

        parts = circuit()["parts"]
    else:
        parts = read(ROOT / "projects" / "STM32" / (chip + ".json"))["parts"]
    if digest(circuit_pack.compact(parts).encode()) != controlled[chip]:
        raise ValueError("引脚、料号或元件声明发生变化，需要重新校核")
    return parts


def catalog():
    data = {}
    for code, v in read(ROOT / "projects/STM32/parts.json").items():
        stock = v["stock"]
        data[code] = (v["manufacturerId"], stock["moq"], stock["checked"], stock["url"])
    with (ROOT / "projects/ESP32/stock.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            data[r["料号"]] = (r["型号"], int(r["MOQ"]), r["查询时间"], r["商品页"])
    if (
        digest(circuit_pack.compact(data).encode())
        != "dbac62edb599bad19a2ce3758d44e94f0d18b126d8a96b61d77eba95414a5d6b"
    ):
        raise ValueError("元件目录与已核对快照不一致，停止生成")
    return data


def proposal(job, text):
    _, head, doc = current(job)
    spec = doc["spec"]
    m = re.fullmatch(
        r"\s*(?:把|将)?\s*([A-Z]+\d+|主控|芯片)\s*(?:换成|换为|改为|替换成)\s*([A-Z0-9._+-]+)\s*",
        text.upper(),
    )
    if not m or spec["kind"] != "board":
        raise ValueError("示例：把 U1 换成 STM32F103ZET6")
    ref, new = m.groups()
    ref = "U1" if ref in ("主控", "芯片") else ref
    parts = parts_for(spec["chip"])
    if ref not in parts:
        raise ValueError("位号不存在")
    lib = catalog()
    old = parts[ref]["code"]
    codes = [k for k, v in lib.items() if new in (k, v[0].upper())]
    if len(codes) != 1 or codes[0] == old:
        raise ValueError("型号未知、重复或与原件相同，禁止写入")
    code = codes[0]
    candidates = [
        (n, p) for n in MCU for p in parts_for(n).values() if p["code"] == code
    ]
    if (
        not candidates
        or (ref.startswith("U") and ref != candidates[0][1]["ref"])
        or not any(
            p["ref"].rstrip("0123456789") == ref.rstrip("0123456789")
            for _, p in candidates
        )
    ):
        raise ValueError("元件类别不符")
    if ref == "U2" and spec["ma"]:
        manual_blocks.require_capacity(spec["ma"], dict(CAPS.values())[code])
    other = candidates[0][1]
    result = dict(
        mode="仅提案，禁止写板",
        baseline=head["version"],
        ref=ref,
        old=lib[old][0],
        new=lib[code][0],
        old_nets=parts[ref]["nets"],
        candidate_reference=other["title"],
        pin_count=len(other["nets"]),
        checks=[
            "按手册核对额定值、极性、封装及引脚",
            "保留板框及接口，局部重布并重跑 ERC/DRC",
            "更新 BOM 和固件后另行确认",
        ],
    )
    if ref == "U1":
        target = candidates[0][0]
        mapping = defaultdict(list)
        for pin, net in other["nets"].items():
            if net:
                mapping[net].append(pin)
        result.update(
            reference_board_mm=BOARD[target][:2],
            mapping={
                p: dict(net=n, candidates=mapping.get(n, []))
                for p, n in parts[ref]["nets"].items()
                if n
            },
        )
    return result


def materials(folder, spec, parts):
    from board_review import documents, rows, attrs

    docs = documents(folder / "Design.epro2")
    footprints = {
        rows(b, "DOCHEAD")[0][1]["uuid"]: rows(b, "META")[0][1]["title"]
        for b in docs["FOOTPRINT"]
    }
    packages = {
        v["Designator"]: footprints[v["Footprint"]]
        for v in attrs(docs["PCB"][0]).values()
        if v.get("Designator")
    }
    lib = catalog()
    groups = defaultdict(list)
    for ref, p in parts.items():
        if p["code"] not in lib:
            raise ValueError("器件未入库 " + ref)
        groups[p["code"]].append(ref)
    with (
        (folder / "bom.csv").open("x", newline="", encoding="utf-8-sig") as bom,
        (folder / "purchase.csv").open("x", newline="", encoding="utf-8-sig") as buy,
    ):
        a, b = csv.writer(bom), csv.writer(buy)
        a.writerow(["料号", "型号", "位号", "单板用量", "规格", "封装"])
        b.writerow(
            [
                "料号",
                "型号",
                "总需求",
                "历史MOQ",
                "建议数下限",
                "历史查询日期",
                "复核入口",
                "状态",
            ]
        )
        for code, refs in sorted(groups.items()):
            model, moq, at, url = lib[code]
            need = len(refs) * spec["quantity"]
            used = {packages[r] for r in refs}
            if len(used) != 1:
                raise ValueError("同料号封装不一致")
            a.writerow(
                [
                    code,
                    model,
                    " ".join(refs),
                    len(refs),
                    parts[refs[0]]["title"],
                    used.pop(),
                ]
            )
            b.writerow(
                [
                    code,
                    model,
                    need,
                    moq,
                    max(need, moq),
                    at,
                    url,
                    "待核实时库存、包装倍数与 MOQ",
                ]
            )


def firmware(folder, spec, parts):
    esp = spec["chip"] == "ESP32"
    led, key = ("IO18", "IO0") if esp else ("PB0", "PA0")
    resistor, button = ("R7", "SW2") if esp else ("R6", "SW3")
    if (
        set(parts[resistor]["nets"].values()) != {led, "LED_A"}
        or set(parts[button]["nets"].values()) != {key, "GND"}
        or parts["D3"]["nets"] != {"1": "GND", "2": "LED_A"}
        or not {led, key}.issubset(parts["U1"]["nets"].values())
    ):
        raise ValueError("固件引脚契约与电路不符")
    ms = spec["ms"]
    blink = spec["logic"] == "blink"
    out = folder / "Demo"
    out.mkdir()
    statements = (
        "uint32_t steps=(now-last)/INTERVAL; last+=steps*INTERVAL; if(steps&1) lit=!lit;"
        if blink
        else "lit = digitalRead(KEY_PIN)==LOW;"
    )
    code = f"""// Arduino {spec["chip"]} / {"ESP32 BOOT is shared. Release before reset." if esp else "STM32duino"}
#include <Arduino.h>
constexpr uint32_t LED_PIN={"18" if esp else led}, KEY_PIN={"0" if esp else key}, INTERVAL={ms};
uint32_t last;
bool lit=false;
void setup() {{
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);
  pinMode(KEY_PIN, INPUT_PULLUP);
  last=millis();
}}
void loop() {{
  const uint32_t now=millis();
  {statements}
  digitalWrite(LED_PIN, lit ? HIGH : LOW);
}}
"""
    (out / "Demo.ino").write_text(code, encoding="utf8")
    states = []
    last = 0
    value = False
    for t, pressed in [
        (0, False),
        (ms - 1, True),
        (ms, True),
        (2 * ms, False),
        (5 * ms, False),
    ]:
        if blink:
            steps = (t - last) // ms
            last += steps * ms
            value ^= bool(steps % 2)
        else:
            value = pressed
        states.append([t, pressed, value])
    if [v[-1] for v in states] != (
        [False, False, True, False, True]
        if blink
        else [False, True, True, False, False]
    ):
        raise ValueError("逻辑轨迹不符合测试向量")
    write(
        folder / "logic.json",
        dict(
            led=led,
            button=key,
            columns=["ms", "pressed", "LED"],
            states=states,
            scope="主机逻辑模型，未编译和烧录。ESP32 的 IO0 兼作启动脚，复位时松开按键。",
        ),
    )


def plan(text, job="", native=False, photo=None):
    if type(native) is not bool:
        raise ValueError("原生模式参数无效")
    prior = None
    head = None
    if job:
        _, head, doc = current(job)
        prior = doc["spec"]
    spec = parse(text, prior, photo is not None)
    if prior and spec == prior:
        raise ValueError("本次没有变化")
    if spec["kind"] == "reference" and native:
        raise ValueError("参考片段不可直接生成原生板")
    result = dict(
        job=job,
        previous=head,
        spec=spec,
        native=native,
        photo=digest(photo if isinstance(photo, bytes) else photo.read_bytes())
        if photo
        else None,
        changed={
            k: [(prior or {}).get(k), v]
            for k, v in spec.items()
            if not prior or prior.get(k) != v
        },
        scope="仅新建评审副本，不下单、不烧录、不改已有工程",
    )
    if spec["kind"] == "board":
        chip = spec["chip"]
        parts = parts_for(chip)
        if parts["U2"]["code"] != CAPS["ESP" if chip == "ESP32" else "U2"][0]:
            raise ValueError("稳压器基线变化")
        lib = catalog()
        circuit_pack.seed(chip)
        result.update(
            mcu=MCU[chip],
            size_mm=BOARD[chip][:2],
            parts=len(parts),
            input_id=digest(
                circuit_pack.compact([parts, lib, circuit_pack.SEEDS[chip]]).encode()
            ),
            regulator=lib[parts["U2"]["code"]][0],
            rating_ma=BOARD[chip][2],
            note="5V USB-C 仅供电，四层参考布局。额定上限未扣主控负载或热降额。仅支持指示灯区域局部迭代。",
        )
    result["approval"] = digest(circuit_pack.compact(result).encode())
    return result


def update(home, expected, head, action):
    path = home / "current.json"
    if (read(path) if path.exists() else None) != expected:
        raise ValueError("版本已更新，需重新预览")
    scratch = home / (uuid4().hex + ".new")
    write(scratch, head)
    write(
        home / ("event-" + uuid4().hex + ".json"),
        dict(action=action, before=expected, after=head),
    )
    os.replace(scratch, path)


def undo(job, expected):
    home, head, doc = current(job)
    if head["version"] != expected or not doc["previous"]:
        raise ValueError("版本变化或没有上一个版本")
    before = doc["previous"]
    if not re.fullmatch("[0-9a-f]{16}", before["version"]):
        raise ValueError("历史版本格式错误")
    prior = home / before["version"]
    plain(prior)
    manifest = prior / "manifest.json"
    if digest(manifest.read_bytes()) != before["digest"]:
        raise ValueError("上个版本的记录已变化")
    for name, h in read(manifest)["files"].items():
        file = prior / name
        if (
            not file.is_relative_to(prior)
            or file.resolve() != file
            or digest(file.read_bytes()) != h
        ):
            raise ValueError("上个版本的产物已变化")
    lock = home / "writer.lock"
    lock.touch(exist_ok=False)
    try:
        update(home, head, before, "undo")
    finally:
        lock.unlink(missing_ok=True)
    return dict(job=job, version=before["version"], path=str(prior), restored=True)


def build(text, approval, job="", native=False, photo=None, progress=print):
    offer = plan(text, job, native, photo)
    if approval != offer["approval"]:
        raise ValueError("未授权此次功能、参数、版本或原生模式")
    spec = offer["spec"]
    root = base()
    if not job:
        job = uuid4().hex[:16]
        (root / job).mkdir()
    home = root / job
    version = uuid4().hex[:16]
    folder = home / version
    lock = home / "writer.lock"
    with lock.open("x"):
        pass
    try:
        folder.mkdir()
        progress("独立版本 " + job + "/" + version)
        write(folder / "plan.json", offer)
        art = spec["kind"] == "art"
        check = None
        if art:
            from artwork_board import scene, proof

            paths = spec.get("strokes") or scene(spec["theme"], photo)
            proof(paths, folder / "proof.png")
            check = circuit_pack.generate(
                folder / "Design.epro2", None, {}, artwork=paths
            )
        elif spec["kind"] == "board":
            chip = spec["chip"]
            parts = parts_for(chip)
            progress("核对器件、原理图和 PCB 焊盘网络")
            check = circuit_pack.generate(
                folder / "Design.epro2", chip, parts, spec["rounds"]
            )
            if offer["previous"] and "rounds" not in offer["changed"]:
                original = home / offer["previous"]["version"] / "Design.epro2"
                (folder / "Design.epro2").write_bytes(original.read_bytes())
            materials(folder, spec, parts)
            firmware(folder, spec, parts)
            from onepass_preview import render

            render(folder, spec, check)
            progress("完成采购草单与固件逻辑试跑")
        else:
            write(folder / "manual.json", spec["card"])
        if check:
            write(folder / "review.json", check)
        native_result = None
        if native:
            import onepass_native

            native_result = onepass_native.check(folder, art, progress)
            write(folder / "native.json", native_result)
            if not art and not native_result["clear"]:
                raise ValueError(
                    f"原生检查未通过，候选未生效。复核 {job}/{version}/native.json"
                )
        if spec["kind"] == "board":
            write(
                folder / "order-review.json",
                dict(
                    release=False,
                    paid=False,
                    submitted=False,
                    quantity=spec["quantity"],
                    design_sha256=digest((folder / "Design.epro2").read_bytes()),
                    pcb_mm=check["rectangle_mm"],
                    copper_layers=len(check["layers"]),
                    native_clear=native_result["clear"] if native_result else None,
                    style_flags=check["route_flags"],
                    next=[
                        "M08 核对叠层、板厂工艺与装配",
                        "M09 复核检查记录与布线候选",
                        "S10 核对供电负载、热与保护",
                        "M11 选择同版本制造文件并确认物料库存、MOQ、包装和报价",
                        "用户最终确认打样、数量、地址与付款，不自动提交",
                    ],
                ),
            )
        if plan(text, offer["job"], native, photo) != offer:
            raise ValueError("输入或授权已变化，未切换版本")
        files = {
            f.relative_to(folder).as_posix(): digest(f.read_bytes())
            for f in folder.rglob("*")
            if "native" not in f.relative_to(folder).parts and f.is_file()
        }
        old = current(job)[2]["files"] if offer["previous"] else {}
        changes = {
            p: {"before": old.get(p), "after": files.get(p)}
            for p in sorted(set(old) | set(files))
            if old.get(p) != files.get(p)
        }
        write(
            folder / "manifest.json",
            dict(
                spec=spec,
                previous=offer["previous"],
                changes=changes,
                fields=offer["changed"],
                files=files,
                release=False,
                routing=check.get("routing") if check else None,
            ),
        )
        head = dict(
            version=version, digest=digest((folder / "manifest.json").read_bytes())
        )
        update(home, offer["previous"], head, "build")
        return dict(
            job=job,
            version=version,
            path=str(folder),
            changed=offer["changed"],
            files=sorted(changes),
            native=native_result,
            release=False,
        )
    finally:
        lock.unlink(missing_ok=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["plan", "build", "undo", "swap", "show"])
    p.add_argument("text", nargs="?", default="")
    p.add_argument("--job", default="")
    p.add_argument("--apply")
    p.add_argument("--native", action="store_true")
    p.add_argument("--photo", type=Path)
    a = p.parse_args()
    if a.photo:
        plain(a.photo)
        if not a.photo.is_file() or a.photo.stat().st_size > 16000000:
            raise ValueError("照片须为本机图片文件，最大 16 MB")
    if a.action == "undo":
        result = undo(a.job, a.apply)
    elif a.action == "show":
        _, head, doc = current(a.job)
        result = dict(head=head, manifest=doc)
    elif a.action == "swap":
        result = proposal(a.job, a.text)
    elif a.action == "build":
        result = build(a.text, a.apply, a.job, a.native, a.photo)
    else:
        result = plan(a.text, a.job, a.native, a.photo)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError) as exc:
        raise SystemExit(str(exc))
