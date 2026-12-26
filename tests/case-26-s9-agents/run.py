"""合成任务单和 CLI 回包，所有写入限定在案例内的临时工程。"""
import io
import json
import re
import secrets
import shutil
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

import m01
import m13
import s9
from m12_archive import replace_json, upgrade
from m13_runtime import command, store, write_session, writer
from m02 import read_json


def run(root):
    local = root / ".eda-master/local/m13"
    local.mkdir(parents=True)
    shutil.copyfile(ROOT / "AGENTS.md", root / "AGENTS.md")
    state = root / ".eda-master/state.json"
    note = root / ".eda-master/handoff.md"
    note.write_text("M05 测试", encoding="utf8")
    replace_json(state, {
        "requirements_baseline": ["DEMO"], "rigor_level": "L2", "stage": "demo",
        "collaboration_mode": "A", "active_module": None, "ga_scope": {"agent": "Qwen Code"},
        "pcb_preflight": {"review_ready": True, "handoff": {"M06": {"pcb_uuid": "PCB"}}},
        "schematic": {"handoff": {"schematic_uuid": "SCH", "page_info": [{"name": "P", "uuid": "p1"}]}}
    })
    name = "projects/ga-local/task.json"
    template = read_json(CASE / "task.json")
    denied = []

    def block(label, fn):
        try:
            fn()
        except (ValueError, KeyError, PermissionError):
            denied.append(label)
        else:
            raise AssertionError(label)

    def preview(**fields):
        replace_json(root / name, dict(template, **fields))
        return s9.prepare(root, name)[2]["approval"]

    def execute(stamp):
        return s9.execute(root, name, stamp)

    failure = ""
    reads = []

    def cli(cmd, **kwargs):
        assert cmd[0] == "lceda-pro"
        if cmd[1] == "doctor":
            value = {"connected": True, "versionMatch": True, "resultChannel": True}
        elif cmd[1] == "session":
            value = [{"sessionId": "S", "origin": "cli", "status": "alive"}]
        elif cmd[1] == "doc":
            value = {"returns": failure != "signature", "params": [], "example": cmd[-1]+"(true, false, true)"}
            if failure == "pipeline" and cmd[-1] not in {
                    "getCurrentPcbInfo", "getStackup", "getCurrentRuleConfiguration", "getNetRules", "getNetlist"}:
                value["params"] = [{"required": False}] * 7
        else:
            assert cmd[1] == "invoke"
            reads.append(cmd[1])
            if "eda.sch_Drc" in cmd[cmd.index("--code")+1]:
                value = {"pages": [["SCH", "p1", "P"]], "violations": []}
            else:
                value = {"uuid": "PCB", "netlist": str(len(reads)) if failure == "change" else "demo",
                         "stack": [1], "rules": {"test": 1}, "netRules": []}
        return SimpleNamespace(stdout=json.dumps({"ok": failure != "cli", "value": value}))

    block("越权指令", lambda: preview(commands=template["commands"]+["shell"]))
    block("缺少门禁", lambda: preview(gates=["session"]))
    block("角色混用", lambda: preview(agent="hermesAgent"))
    block("缺少独立确认", lambda: preview(module="M14", operation="pipeline", criteria="confirmed_drc_zero"))
    stamp = preview()
    with writer(local) as key:
        block("并发写", lambda: execute(stamp))
        with patch.dict("os.environ", {"EDA_M13_OWNER": key}), write_session(local):
            assert (local / "writer.lock").is_dir()
    note.write_text("M05 变更", encoding="utf8")
    block("交接过期", lambda: execute(stamp))
    assert not reads

    with patch.object(m01, "subprocess", SimpleNamespace(run=cli)):
        task = execute(preview())["task"]
        assert task["calls"] == 16 and task["success_rate"] == 1 and task["tokens"] == 4
        assert "估算 token 4" in (root / task["report"]).read_text(encoding="utf8")
        block("任务重放", lambda: execute(stamp))
        sch = execute(preview(id="sch", module="M04", operation="erc", criteria="erc_zero"))
        assert sch["result"]["verified"] and sch["task"]["erc_rounds"] == 1
        assert sch["task"]["switches"] == sch["task"]["compliance"] == 1
        for failure in ("signature", "change", "cli"):
            count = len(reads)
            stopped = execute(preview(id=failure))
            assert not stopped["result"]["verified"] and stopped["result"]["options"] == s9.RETRY
            assert len(reads)-count == (2 if failure == "change" else 0)
            assert stopped["task"]["failures"] == int(failure == "cli")
        failure = ""
        stamp = preview(id="wx", channel="clawbot")
        block("通道绕行", lambda: execute(stamp))
        replace_json(local / "plan.json", {"version": "v1", "stages": [{"module": "M05", "s9_ticket": name}]})
        auth = dict(token=secrets.token_hex(32), account="demo", sender="mock")

        def send(text):
            return command(dict(auth, channel="openclaw-weixin", text=text), auth, root)

        answer = "确认 " + re.search(r"确认 ([a-f0-9]+)", send("触发流水线"))[1] + " A"
        assert "已确认" in send(answer)
        block("确认重放", lambda: send(answer))
        with store(local) as data:
            job = data.pop("job")
        m13.execute(root, job, lambda message: None)
        rows = s9.evaluation(read_json(state))
        assert rows[-1]["id"] == "wx" and rows[-1]["status"] == "已回读"
        for n in range(1, 10):
            assert execute(preview(id=f"sim{n}", vendor=f"SIM{n}"))["result"]["verified"]
        vendors = {row["vendor"] for row in s9.evaluation(read_json(state))}
        assert len(vendors) == 10
        failure = "pipeline"
        script = "projects/ga-local/build-Test-authoring.py"
        board = dict(board="Test", data_kind="project", version="1", inputs={})
        (root / script).write_text("BOARD = " + repr(board), encoding="utf8")
        inputs = dict(session="S", schematic_session="SCH", script=script,
                      confirm_nc="a"*64, confirm_write="b"*64)

        def fake_pipeline(opts, folder, progress):
            assert opts.confirm_nc == "a"*64 and opts.confirm_write == "b"*64
            from workflow import persist, describe
            summary = dict(complete=True, drc=0, report="mock", events=[{"cached": False}], next="M11")
            previous = read_json(state)
            new = dict(previous, pipeline=summary, drc_review={"rounds": [["demo"], []]})
            persist(root,previous,describe(new, "M14",summary,True,"M11"))
            return summary

        with patch.object(s9, "ROOT", root), patch("m11.STATE", state), patch("m14.pipeline", fake_pipeline):
            before = len(reads)
            pipe = execute(preview(id="pipeline", module="M14", operation="pipeline",
                                   criteria="confirmed_drc_zero", inputs=inputs))
            assert pipe["result"]["verified"] and pipe["task"]["drc_rounds"] == 2
            assert len(reads) == before+2
        failure = ""
        replace_json(state, dict(read_json(state), rigor_level="L1"))
        assert "tokens" not in execute(preview(id="lite"))["task"] and not s9.evaluation(read_json(state))

    record = {"batch": "B", "approve_upgrade": True, "stable": [{"scope": "模拟任务", "lesson": "核对版本"}]}
    result = {"evolution": {"issues": ["缺少交接"]}}
    assert upgrade(root, record, result) == upgrade(root, record, result) == 1
    m01.knowledge(root, "add", "blacklist", content="模拟错误")
    assert upgrade(root, record, result) == 2
    folder = root / "skills/pcb-skill"
    assert read_json(folder / "backups/baseline.json")["version"] == 0
    assert read_json(folder / "backups/latest.json") == read_json(folder / "versions/v1.json")
    assert read_json(folder / "current.json") == read_json(folder / "versions/v2.json")
    status = m01.status(root)
    assert "模拟错误" in status["preflight"] and "v2" in status["startup"]
    assert status["pcb_skill"]["rules"] == record["stable"] and status["S9"]["integration"] == s9.HERMES
    return {"输入": "合成工程、模拟 CLI 与微信事件", "拦截": denied, "暂停": ["签名不符", "回读变化", "调用失败"],
            "模拟厂商数": len(vendors), "首单CLI调用": task["calls"], "首单估算token": task["tokens"],
            "微信确认后回读": True, "模拟M14检查轮次": pipe["task"]["drc_rounds"],
            "L1免评测": True, "临时技能版本": status["pcb_skill"]["version"]}


if __name__ == "__main__":
    with TemporaryDirectory(dir=CASE) as temp, redirect_stdout(io.StringIO()), \
            patch.dict("os.environ", {"EDA_SHARED_LOCK": "", "EDA_M13_OWNER": ""}):
        output = run(Path(temp))
    print(json.dumps(output, ensure_ascii=False, indent=2))
