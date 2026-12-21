import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import postflight as pf
import task_mode as mode
import mounting

state = {
    "schematic": {
        "data_kind": "project",
        "review_ready": True,
        "handoff": {"board": "demo"},
    }
}
opts = {"scope": "schematic"}
with (
    TemporaryDirectory(dir=ROOT) as temp,
    patch.object(mode, "ROOT", Path(temp)),
    patch.object(pf, "ROOT", Path(temp)),
):
    root = Path(temp)
    config = root / ".eda-master/state.json"
    mode.save(config, state)
    with patch.object(pf.m11, "STATE", config):
        mode.switch("on")
        token = mode.ticket()
        f = config.parent / "local/task-mode.json"
        d = json.loads(f.read_text("utf8"))
        del d["epoch"]
        mode.save(f, d)
        assert not mode.active()
        try:
            mode.check(token)
            raise AssertionError
        except ValueError:
            pass
        f.write_text("{", encoding="utf8")
        assert not mode.active()
        mode.switch("off")
        first = pf.process(state, {"verify": False, "simulate": True}, **opts)
        assert first["verdict"] == "证据不足"
        problem = {"status": "发现问题", "issues": ["示例超限"], "plan_id": "first"}
        with patch.object(pf, "simulate", return_value=problem) as simulate:
            second = pf.process(state, {}, **opts)
            assert (
                simulate.call_count == 1 and second["questions"][0]["key"] == "repair"
            )
            third = pf.process(state, {"repair": "no"}, **opts)
            assert third["verdict"] == "发现问题" and simulate.call_count == 1
        records = pf.history(state, "schematic")
        assert len(records) == 3 and all((root / r["path"]).is_file() for r in records)
        assert pf.history(state, "board") == []
        (root / records[0]["path"]).write_text("{}", encoding="utf8")
        assert any(r["verdict"] == "记录损坏" for r in pf.history(state, "schematic"))
        latest = root / third["report"]
        third["simulate"]["issues"] = ["伪造"]
        mode.save(latest, third)
        try:
            pf.process(state, {"repair": "yes"}, **opts)
            raise AssertionError
        except ValueError:
            pass
        assert pf.process(state, {}, **opts)["status"] == "等待选择"
        assert (
            pf.process(state, {"verify": False, "simulate": False}, **opts)["verdict"]
            == "已跳过"
        )
        mode.switch("start")
        assert not pf.history(state, "schematic")
assert (
    mounting.classify({"package": "SMD-8 插件", "mount": "贴片", "code": "C1"})[0]
    == mounting.UNKNOWN
)
print(
    json.dumps(
        {
            "任务记录损坏": "恢复逐题",
            "缺少工况后重试": "重新计算",
            "同版复核次数": len(records),
            "异常后不改图": "保留问题",
            "损坏记录": "禁止沿用改图决定",
        },
        ensure_ascii=False,
    )
)
