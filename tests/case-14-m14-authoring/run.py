"""离线同版流水线、检查点和异常回滚验证。"""

import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

import m14
from m11 import read_json
from m14_author import SEED, declaration, generate, resolve_pin
from m14_eda import transaction


def run():
    denied = []

    def reject(name, action):
        try:
            action()
        except ValueError:
            denied.append(name)
        else:
            raise AssertionError(name)

    script = CASE / "build-Demo14-authoring.py"
    args = SimpleNamespace(script=script, example=True, full=False, confirm_nc=None)
    board, _ = declaration(script)
    state = read_json(CASE / "upstream.json")
    original = generate(board, state)
    assert original["auto_nc"]["pins"] == ["U1.7"]
    assert SEED["USB_TYPE_A"]["pins"]["3"] == "USB_DP_S"
    for key in ("manual_review", "schematic", "pcb_preflight"):
        stale = deepcopy(state)
        stale[key]["review_ready"] = False
        reject(key, lambda s=stale: generate(board, s))
    invalid = deepcopy(state)
    invalid["schematic"]["erc"]["errors"] = 1
    reject("ERC 非零", lambda: generate(board, invalid))
    invalid["schematic"]["erc"]["errors"] = 0
    invalid["manual_review"]["handoff"]["M04"].clear()
    reject("缺少手册", lambda: generate(board, invalid))
    reject("NC 接网", lambda: resolve_pin("U1.7", "nc", "GND", None, board["networks"]))
    reject(
        "输入脚悬空",
        lambda: resolve_pin("U1.7", "input", None, None, board["networks"]),
    )
    for name in ("上拉", "下拉", "接地"):
        rule = {
            "action": name,
            "basis": "模拟偏置表",
            "net": "GND" if name == "接地" else "IO",
            "resistor": "R1",
        }
        assert (
            resolve_pin("U1.7", "input", None, rule, board["networks"])[1]["action"]
            == name
        )
    with TemporaryDirectory(dir=CASE) as tmp:
        directory = Path(tmp)
        args.script = directory / script.name
        args.script.write_text("import os\nBOARD={}", encoding="utf8")
        reject("可执行语句", lambda: declaration(args.script))
        args.script.write_bytes(script.read_bytes())

        def start():
            return m14.pipeline(args, directory, lambda _: None)

        pending = start()
        assert not pending["complete"] and not (directory / "geometry").exists()
        args.confirm_nc = pending["approval"]
        assert args.confirm_nc == read_json(CASE / "confirmation.json")["approval"]
        first = start()
        assert all(not e["cached"] for e in first["events"])
        assert all(e["cached"] for e in start()["events"])
        args.script.write_text(
            script.read_text(encoding="utf8") + "\n# 修改声明\n", encoding="utf8"
        )
        changed = start()
        assert not changed["complete"] and changed["approval"] != args.confirm_nc
        args.confirm_nc = changed["approval"]
        assert all(not e["cached"] for e in start()["events"])
        args.full = True
        with patch("m14.m07.assess", side_effect=ValueError("模拟断点")):
            reject("布线中断", start)
        assert read_json(directory / "wires/checkpoint.json")["status"] == "failed"
        args.full = False
        recovered = start()
        hits = [e["stage"] for e in recovered["events"] if e["cached"]]
        assert hits == ["generate", "geometry"]
        (directory / "geometry/output.json").write_text("{}", encoding="utf8")
        assert [e["cached"] for e in start()["events"]] == [True, False, False, False]
        out = read_json(directory / "build/output.json")
        package = ROOT / out["release"]["folder"]
        (package / out["release"]["files"][0]["name"]).write_bytes(b"tampered")
        reject("交付物篡改", start)
        rollback = []
        editor = SimpleNamespace(
            uuid="test",
            folder=directory,
            read=lambda: len(rollback),
            restore=lambda value: rollback.append(value),
        )

        def write(ops):
            rollback.append(ops)
            if len(ops) > 1:
                raise ValueError("模拟写入失败")

        editor.apply = write
        try:
            with transaction(editor, "test", [1, 2, 3]):
                raise AssertionError("未触发回滚")
        except ValueError:
            assert rollback == [[1], [2, 3], 0]
    return {
        "data_kind": "fixture",
        "阶段": list(m14.STAGES),
        "断点命中": hits,
        "自动NC": original["auto_nc"]["pins"],
        "网络数": len(original["networks"]),
        "DRC轮次": [len(row) for row in out["drc_review"]["rounds"]],
        "产物数": len(out["release"]["files"]),
        "拦截": denied,
        "试写和回滚": "模拟首项回读后批量失败，已恢复",
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
