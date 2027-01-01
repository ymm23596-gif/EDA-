"""桌面操作边界的离线回归。全部外部调用使用替身，历史数据为独立合成样本。"""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import studio_actions as sa


def reject(action, **fields):
    try:
        desk.call(action, fields)
    except ValueError:
        return
    raise AssertionError("未拒绝 " + action)


incoming = sa.agent.pretty(sa.agent.DEMO)
desk = sa.Actions(incoming)
with (
    patch.object(sa.model_api, "send", side_effect=AssertionError("禁止外部请求")),
    patch.object(sa.agent, "setup", return_value={"diagnosed": True}) as setup,
):
    home = desk.call("init", {})
    assert len(home["catalog"]) == 100 and home["incoming"] == incoming
    assert all(set(p) == {"id", "name", "env"} for p in home["providers"])
    assert "M04" in home["modules"] and "ZET6" in home["chips"]
    json.dumps(home, allow_nan=False)
    assert desk.call("component", {"code": "M04"})["text"]
    example = desk.call("component", {"code": "G04"})
    assert example["command"].endswith("--parts G04")
    assert desk.call("review", {"text": json.dumps(example["example"])})[
        "local_result"
    ]["results"]
    assert desk.call("review", {"text": incoming})["tool"] == "redraw"
    assert "TEST_TASK" in desk.call("prompt", {"module": "M01", "task": "TEST_TASK"})
    reject("component", code="G04 --invalid")
    reject("shell")
    reject("init", unexpected=1)
    reject("setup", target="web")
    reject("clear", target="all")
    setup.assert_not_called()
    desk.call("setup", {"target": "mcp"})
    setup.assert_called_once_with(mcp=True, eda=False)

    model = {
        "provider": "custom",
        "model": "local-test",
        "base": "http://127.0.0.1:1250",
        "task": "local input",
        "module": "M01",
    }
    board = {"chip": "C8T6", "style": "标签画法", "rules": None}
    with (
        patch.object(sa.engine, "request", return_value={"ok": True}) as send,
        patch.object(sa.native, "preview", return_value={"approval": "local-digest"}),
        patch.object(sa.native, "execute", return_value={"review": {}}) as run,
    ):
        original = desk.call("model_preview", model)
        first = original["ticket"]
        second = desk.call("model_preview", dict(model, model="second-model"))["ticket"]
        assert first != second
        reject("model_send", ticket=first, secret="")
        reject("model_send", ticket=second, secret="")
        request = desk.call("model_preview", model)
        preview = desk.call("board_preview", board)
        assert "local input" in request["prompt"]
        assert not send.called and not run.called
        reject(
            "model_send",
            ticket=request["ticket"],
            secret="",
            base="http://localhost:9000",
        )
        assert desk.call(
            "model_send", {"ticket": request["ticket"], "secret": "placeholder"}
        ) == {"ok": True}
        assert send.call_count == 1 and send.call_args.args[0][3] == request["url"]
        reject("model_send", ticket=request["ticket"], secret="")
        desk.call("board_run", {"ticket": preview["ticket"]})
        assert run.call_args.args == ("C8T6", "local-digest", "标签画法", None)
        reject("board_run", ticket=preview["ticket"])
        reject("board_run", ticket="arbitrary", path="../")
        reject("board_preview", **dict(board, chip="../"))
        reject("board_preview", **dict(board, rules=[]))
        new = desk.call("board_preview", dict(board, style=None))
        desk.call("clear", {"target": "board"})
        reject("board_run", ticket=new["ticket"])
        reject("board_run", ticket=first)
        assert run.call_count == 1 and send.call_count == 1
        with patch.object(
            sa.engine, "request", side_effect=ValueError("local failure")
        ) as failing:
            single = desk.call("model_preview", model)["ticket"]
            reject("model_send", ticket=single, secret="")
            reject("model_send", ticket=single, secret="")
            assert failing.call_count == 1

scratch = sa.engine.workspace(ROOT)
for part in ("desktop", "tmp"):
    scratch = scratch / part
    scratch.mkdir(exist_ok=True)
    sa.plain(scratch)
with (
    TemporaryDirectory(dir=scratch) as tmp,
    patch.object(sa, "ROOT", Path(tmp).resolve()) as base,
):
    local = base / ".local"
    job = local / "board-sample"
    job.mkdir(parents=True)
    report = {
        "project": ".local/board-sample/project/STM32F103C8T6.eprj3",
        "source_unchanged": True,
        "review": {
            "erc": {},
            "drc_count": 0,
            "ratlines": 0,
            "components": 2,
            "endpoints": 4,
            "clear": True,
        },
        "sensitive": "not-for-display",
    }
    history = job / "review.json"
    history.write_text(json.dumps(report), encoding="utf8")
    rows = desk.call("recent", {})
    assert len(rows) == 1 and rows[0]["chip"] == "C8T6" and rows[0]["clear"]
    assert "not-for-display" not in str(rows)
    report["review"]["erc"] = {"GRID": 1}
    history.write_text(json.dumps(report), encoding="utf8")
    assert not desk.call("recent", {})[0]["clear"]
    report["project"] = "../untrusted.eprj3"
    history.write_text(json.dumps(report), encoding="utf8")
    assert desk.call("recent", {}) == []
    history.write_text("invalid json", encoding="utf8")
    assert desk.call("recent", {}) == []
    script = job / "build-Example-authoring.py"
    script.write_text("BOARD = {}", encoding="utf8")
    jobargs = {
        "script": script.relative_to(base).as_posix(),
        "pcb": "pcb-id",
        "sch": "sch-id",
        "ticket": "",
    }
    nc = {"complete": False, "approval": "nc-hash"}
    plan = {"complete": False, "write_plan": "write-hash"}
    with patch.object(
        sa.engine, "authoring", side_effect=[nc, nc, nc, plan, {"complete": True}]
    ) as m14:
        reject("pipeline", **dict(jobargs, script="../build-Example-authoring.py"))
        reject("pipeline", **dict(jobargs, pcb="--session evil"))
        reject("pipeline", **dict(jobargs, write="write-hash"))
        m14.assert_not_called()

        def resume(ticket):
            return desk.call("pipeline", dict(jobargs, ticket=ticket))

        prev = resume("")["ticket"]
        reject("pipeline", **dict(jobargs, ticket=prev, sch="other-id"))
        prev = resume("")["ticket"]
        script.write_text("BOARD = {'changed':1}", encoding="utf8")
        reject("pipeline", **dict(jobargs, ticket=prev))
        accepted = resume("")["ticket"]
        ready = resume(accepted)["ticket"]
        assert m14.call_args.args[3:5] == ("nc-hash", None)
        assert resume(ready) == {"complete": True}
        assert m14.call_args.args[3:5] == ("nc-hash", "write-hash")
        reject("pipeline", **dict(jobargs, ticket=ready))

print(
    json.dumps(
        {
            "passed": True,
            "real_eda_calls": 0,
            "online_calls": 0,
            "catalog": len(home["catalog"]),
        }
    )
)
