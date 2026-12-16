"""M16 本地回归。所有板端记录均在临时目录模拟。"""

import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from m10 import file_digest
from m11 import save_state
from m12_archive import replace_json
from m16 import CASE, ROOT, archive_record, generate, read_json, sync, verify_lab
from m16_bsp import allocate, resolve


def run():
    old = read_json(CASE / "old.json")
    current = read_json(CASE / "current.json")
    rejected = []

    def reject(label, call):
        try:
            call()
        except (ValueError, KeyError):
            rejected.append(label)
        else:
            raise AssertionError(label)

    def invalid(label, change):
        row = deepcopy(current)
        c = row["manifest"]["firmware_contract"]
        change(
            c,
            c["bsp"]["devices"],
            row["state"]["manual_review"]["handoff"]["M04"]["SIM-B"]["mcu"],
        )
        reject(label, lambda: resolve(**row))

    invalid("契约版本", lambda c, d, m: c.update(compatibility=[]))
    invalid("网表", lambda c, d, m: d[0]["pins"]["OUT"].update(net="wrong"))
    invalid("引脚重复", lambda c, d, m: d[1]["pins"].update(TX=d[0]["pins"]["OUT"]))
    invalid("手册缺脚", lambda c, d, m: m["pins"].pop("14"))
    invalid("AF 不匹配", lambda c, d, m: m["pins"]["5"]["af"].pop("UART2_TX"))
    invalid("时钟不可用", lambda c, d, m: c["bsp"].update(clock_hz=1))
    invalid("DMA 冲突", lambda c, d, m: [a.update(dma="DMA5") for a in d[1:]])
    invalid(
        "中断冲突",
        lambda c, d, m: [a.update(irq=["IRQ1"]) for a in m["instances"].values()],
    )
    invalid("调试脚占用", lambda c, d, m: c["debug"][0].update(pin="1"))
    invalid("残缺 I2C", lambda c, d, m: d[3]["pins"].pop("SCL"))
    assert allocate({"a": ["x", "y"], "b": ["x"]}) == {"a": "y", "b": "x"}
    with TemporaryDirectory(dir=CASE) as tmp:
        parent = Path(tmp).resolve()
        v1 = generate(**old, parent=parent)
        v2 = generate(**current, parent=parent, old=v1["model"])
        changes = [r["item"] for r in v2["migration"]]
        assert {"console.TX", "console.irq", "console.dma", "clock", "cpu"} <= set(
            changes
        )
        assert v2["hil"]["status"] == "未验证" and v2["compile"]["status"] == "未执行"
        modified = deepcopy(current)
        modified["manifest"]["firmware_contract"]["version_readout"] = "v3"
        assert (
            generate(**modified, parent=parent)["model"]["contract_id"]
            != v2["model"]["contract_id"]
        )
        light = deepcopy(current)
        light["state"]["rigor_level"] = light["state"]["schematic"]["handoff"][
            "rigor_level"
        ] = "L1"
        l1 = generate(**light, parent=parent, old=v1["model"])
        assert not l1["migration"] and "Migration.md" not in l1["files"]
        assert "port_uart" not in (ROOT / l1["folder"] / "bsp.h").read_text()
        reject("模拟冒充实测", lambda: generate(**current, parent=parent, lab={}))
        (ROOT / v2["folder"] / "bsp.c").write_text("tampered")
        reject(
            "输出有改动", lambda: generate(**current, parent=parent, old=v1["model"])
        )
        with (
            patch("m16.ROOT", parent),
            patch("m11.ROOT", parent),
            patch("m11.STATE", parent / ".eda-master/state.json"),
        ):
            s = deepcopy(old["state"])
            sync(s, old["manifest"])
            directory = parent / ".eda-master"
            replace_json(directory / "state.json", s)
            (directory / "handoff.md").write_text("模拟 M16 交接",encoding="utf8")
            path = parent / "exports/release/demo/Manifest.json"
            path.parent.mkdir(parents=True)
            replace_json(path, current["manifest"])
            new = {
                **s,
                **current["state"],
                "release": {
                    "status": "已导出",
                    "folder": "exports/release/demo",
                    "manifest_sha256": file_digest(path),
                },
            }
            save_state(s, new)
            assert read_json(directory / "state.json") == new
            assert (directory / "handoff.md").read_text("utf8") == "模拟 M16 交接"
            baseline, = (directory / "local/checkpoints").glob("*.json")
            assert read_json(baseline)["state"] == s
            rec = archive_record(new, current["manifest"])
            assert rec["model"] == v2["model"] and rec["migration"] == v2["migration"]
            reject("归档旧契约", lambda: archive_record(new, modified["manifest"]))
            log = parent / "projects/synthetic.txt"
            log.write_text("simulated only")
            sha = file_digest(log)
            record = {
                "log": "projects/synthetic.txt",
                "sha256": sha,
                "tool": "simulated",
                "exit": 0,
            }
            lab = {
                "data_kind": "project",
                "source_hashes": v2["files"],
                "contract_id": v2["model"]["contract_id"],
                "build": dict(record, image=record["log"], image_sha256=sha),
                "flash": dict(record, verified=True, verified_sha256=sha, board="test"),
                "readback": dict(
                    record,
                    board="test",
                    image_sha256=sha,
                    hardware="v2.0",
                    firmware="demo-v2.0",
                    clock_hz=64000000,
                    levels={"P1": 0, "P6": 1},
                    adc={"sense": {"min": 0, "value": 1, "max": 2}},
                    loopback={
                        k: {"tx": "ab", "rx": "ab"}
                        for k in ("console", "sensor", "store")
                    },
                ),
            }

            def validate(data):
                return verify_lab(v2["model"], v2["files"], data)

            assert validate(lab)["records"]
            reject(
                "烧录失败",
                lambda: validate(dict(lab, flash=dict(lab["flash"], exit=1))),
            )
            for label, change in [
                ("镜像混版", {"image_sha256": "wrong"}),
                ("时钟读数", {"clock_hz": 0}),
                ("电平", {"levels": {"P1": 1}}),
                ("回环", {"loopback": {"console": {"tx": "ab", "rx": "00"}}}),
            ]:
                reject(
                    label,
                    lambda change=change: validate(
                        dict(lab, readback=dict(lab["readback"], **change))
                    ),
                )
    return {
        "来源": "合成输入",
        "引脚": len(v2["model"]["rows"]),
        "迁移差异": len(changes),
        "拦截": rejected,
        "同步重生成": True,
        "板端": "未执行",
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
