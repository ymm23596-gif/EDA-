"""M14 通过 M11 接入 M18 的离线集成测试。"""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from copy import deepcopy

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests/case-35-m18-manual")]
import m11
import m14
from sample import NET, BOM, sample


def run(tmp):
    req = m11.read_json(m11.CASE / "request.json")
    a = sample()
    options = dict(a["manual"])
    options.pop("enabled")
    req.update(project=a["project"], selections=["bom", "gerber"], manual=options)
    args = SimpleNamespace(example=False, client="mock", session="mock", schematic_session="mock")
    state = m11.fixture()
    state["routing"] = {"handoff": {"M08": {}}}
    calls = []

    def native(session, uuid, key, record, *, capture=None):
        assert uuid == req["pcb_uuid"]
        calls.append(key)
        if key == "bom":
            if options.get("enabled") is False:
                assert capture is None
            else:
                capture.update(batch)
            return BOM.encode()
        return m11.checked_source(m11.CASE, req["native_files"][key])

    def confirm():
        assert calls == ["bom", "gerber"]
        calls.append("确认")
        return True

    def build():
        calls.clear()
        data = {"release": req, "finish": {}, "review": {}}
        with (
            patch.object(m14, "ROOT", tmp),
            patch("m08_eda.snapshot"),
            patch("m08.assess", return_value=state["finishing"]),
            patch("m09.gate", return_value=req),
            patch("m09.project_review", return_value=state["drc_review"]),
            patch("m11.live"),
            patch("m11.native_file", side_effect=native),
            patch("m18.ask", side_effect=confirm),
            patch("m18.engines", return_value=[]),
        ):
            out = m14.build(state, args, data, tmp)
        m14.verify_package(out, state)
        assert calls == ["bom", "gerber"] + ([] if "enabled" in options else ["确认"])
        return out["release"]

    batch = {"reason": "模拟网表缺失"}
    missing = build()
    assert missing["M18"]["status"] == "跳过"
    batch = {"netlist": NET}
    good = build()
    assert good["folder"] != missing["folder"]
    assert good["M18"] == state["release"]["M18"] and good["M18"]["status"] == "双版本"
    folder = ROOT / good["folder"]
    assert (folder / good["M18"]["files"][0]).is_file()
    assert build() == good
    options["enabled"] = False
    assert "M18" not in build() and "M18" not in state["release"]
    blocked = []
    for key in ("文件重名", "长度错误", "孤立 PDF", "工程串版", "漏登手册"):
        obj = deepcopy(good)
        if key == "文件重名":
            obj["files"].append(obj["files"][0])
        if key == "长度错误":
            obj["files"][0]["bytes"] += 1
        if key == "孤立 PDF":
            obj["M18"]["files"] = ["demo.pdf"]
        if key == "工程串版":
            obj["pcb_uuid"] = "other"
        if key == "漏登手册":
            obj.pop("M18")
        m11.jsonfile(folder / "Manifest.json", obj)
        try:
            m11.verify(folder, obj, state)
        except ValueError:
            blocked.append(key)
        else:
            raise AssertionError(key)
    return {
        "来源": "模拟 EDA，实际 HTML 与目录回读",
        "导出批次": 4,
        "同一请求网表恢复": True,
        "显式关闭不取网表": True,
        "拦截": blocked,
    }


if __name__ == "__main__":
    with TemporaryDirectory(dir=Path(__file__).parent) as temp:
        print(json.dumps(run(Path(temp)), ensure_ascii=False, indent=2))
