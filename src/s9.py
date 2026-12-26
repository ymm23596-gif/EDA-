"""S9 受托任务。只执行固定工程入口，不解释任务文本为命令。"""
import interactions as qa
import argparse
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import m01
from m02 import ROOT, read_json, text_value
from controller import engine_digest
from m10 import digest, file_digest
from m12_archive import replace_json
from m13_runtime import writer

HERMES = "pcbagent.integration.hermes"
COMMANDS = {"doctor", "session list", "doc api", "invoke"}
ACTIONS = {"M04": "erc", "M05": "readback", "M14": "pipeline"}
RETRY = qa.options(["A 重试", "B 换方案 ⭐ 先复核失败环节", "C 人工接力", "D 其它____"])


def require(ok, why):
    if not ok:
        raise ValueError("S9 " + why)


def scope(state):
    flags = state.get("ga_scope") or {}
    if not (state.get("s9") or "S9" in state.get("active_special_packs", [])
            or any(flags.get(k) for k in ("agent", "hermes", "clawbot", "skill"))):
        return {}
    return {"planner": "对话模型负责规划、审查和教学", "executor": flags.get("agent", "本地 GA"),
            "integration": HERMES, "channel": "M13 / OpenClaw 微信 ClawBot",
            "accounting": state["rigor_level"] != "L1"}


def evaluation(state):
    if state["rigor_level"] == "L1":
        return []
    baseline = digest(state.get("requirements_baseline"))
    return [item for item in state.get("s9", {}).get("tasks", [])
            if item["baseline"] == baseline and "tokens" in item]


def project_file(root, name, suffix):
    base = root / "projects"
    path = (root / name).resolve()
    require(not Path(name).is_absolute() and ".." not in Path(name).parts
            and path.is_relative_to(base) and path.suffix == suffix and path.is_file(),
            "只接受 projects 内登记的输入文件")
    return path


def prepare(root, name):
    ticket = read_json(project_file(root, name, ".json"))
    module = ticket["module"]
    require(module in ACTIONS and ticket["operation"] == ACTIONS[module], "模块或操作未开放")
    fields = {"id", "module", "operation", "agent", "model", "vendor", "goal", "inputs", "gates",
              "criteria", "commands", "entry", "channel", "interventions", "usage"}
    require(set(ticket) <= fields, "任务单含未授权字段")
    for k in ("id", "agent", "model", "vendor", "goal"):
        require(text_value(ticket[k]) and "\n" not in ticket[k] and "\r" not in ticket[k], "缺失或多行字段 "+k)
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", ticket["id"]), "任务编号格式")
    require(ticket["entry"] in ("local", HERMES) and ticket["channel"] in ("local", "clawbot"),
            "入口或通道不符")
    require(ticket["agent"].strip().casefold() not in ("hermesagent", "openclaw", "clawbot", "planner", HERMES),
            "集成入口、通道或规划者不能代替执行 GA")
    require(isinstance(ticket["commands"], list) and len(ticket["commands"])==len(COMMANDS) and set(ticket["commands"]) == COMMANDS,
            "CLI 白名单不符")
    require(ticket["gates"] == ["session", "signature", "readback"]
            and ticket["criteria"] == {"M04": "erc_zero", "M05": "same_snapshot",
                                       "M14": "confirmed_drc_zero"}[module], "门禁或完成判据不符")
    inputs = ticket["inputs"]
    required = {"session"}
    if module == "M14":
        required.update(("script", "schematic_session", "confirm_nc", "confirm_write"))
    require(set(inputs) == required and all(text_value(v) for v in inputs.values()), "输入字段不符")
    for k in ("session", "schematic_session"):
        if k in inputs:
            require(not inputs[k].startswith("-") and not re.search(r"\s", inputs[k]), "无效会话")
    state = read_json(root / ".eda-master/state.json")
    handoff = (root / ".eda-master/handoff.md").read_text(encoding="utf-8-sig")
    require(handoff.strip() and state.get("requirements_baseline"), "缺工程基线或交接备忘")
    require(state["rigor_level"] in ("L1", "L2", "L3"), "缺分级")
    require(not state.get("active_module") or state["active_module"] == module, "须先卸载当前模块")
    require(not any(row["id"] == ticket["id"] for row in state.get("s9", {}).get("tasks", [])),
            "已记账的任务不得重放，请用新编号")
    if state["rigor_level"] != "L1":
        n = ticket.get("interventions")
        require(type(n) is int and n >= 0, "人工干预次数无效")
        usage = ticket.get("usage", [])
        require(isinstance(usage, list) and all(type(v) is int and v > 0 for v in usage),
                "GA 每次调用的输入输出总字节数无效")
    files = {}
    if module == "M14":
        from m14_author import declaration
        script = project_file(root, inputs["script"], ".py")
        board, code = declaration(script)
        require(board["data_kind"] == "project", "不能向工程提交合成输入")
        files[inputs["script"]] = code
        for path in board["inputs"].values():
            files[path] = file_digest(project_file(root, path, ".json"))
        for k in ("confirm_nc", "confirm_write"):
            require(re.fullmatch("[a-f0-9]{64}", inputs[k]), "缺 M14 独立确认")
    skill = root / "skills/pcb-skill/current.json"
    skill_data = read_json(skill) if skill.exists() else {}
    engine = engine_digest(root)
    stamp = digest([ticket, state, handoff, files, skill_data, engine])
    return ticket, state, {"approval": stamp, "module": module, "operation": ticket["operation"],
                           "goal": ticket["goal"], "agent": ticket["agent"], "inputs": sorted(files),
                           "gates": ticket["gates"], "criteria": ticket["criteria"],
                           "commands": sorted(COMMANDS), "skill_version": skill_data.get("version", 0),
                           "handoff": digest(handoff), "channel": ticket["channel"], "entry": ticket["entry"]}


def preflight_pipeline():
    # 变更前核对 M14 使用的原生接口；M04、M06、M07 和导出另有各自的签名检查。
    methods = {
        "SYS_FileManager": {"getDocumentSource": 0, "setDocumentSource": 1},
        "DMT_EditorControl": {"openDocument": 1, "waitForDocumentReady": 2},
        "DMT_SelectControl": {"getCurrentDocumentInfo": 0},
        "PCB_PrimitiveComponent": {"getAll": 0, "get": 1, "modify": 2},
        "PCB_PrimitiveString": {"getAll": 0, "get": 1, "modify": 2},
        "PCB_PrimitiveLine": {"create": 7, "get": 1},
        "PCB_PrimitiveVia": {"create": 5, "get": 1},
        "PCB_PrimitivePour": {"getAll": 0, "rebuildAllCopperRegions": 0},
        "PCB_PrimitivePoured": {"getAll": 0},
        "PCB_Drc": {"check": 3},
    }
    for cls, entries in methods.items():
        for method, count in entries.items():
            doc = m01.query("lceda-pro", "doc", "api", "--class-name", cls, "--method-name", method)
            params = doc.get("params")
            require(doc.get("returns") and isinstance(params, list)
                    and sum(bool(a["required"]) for a in params) <= count <= len(params),
                    f"签名需复核 {cls}.{method}")


def perform(root, ticket, state, progress):
    args = ticket["inputs"]
    session = args["session"]
    if ticket["module"] == "M04":
        from m04_eda import native_check
        target = state["schematic"]["handoff"]
        page_info = state.get("drc_review", {}).get("handoff", {}).get("M11", {}).get("pages")
        pages = target.get("page_info") or page_info
        require(pages and all(p.get("name") and p.get("uuid") for p in pages), "缺受控原理图页名或 UUID")
        source = {"uuid": target["schematic_uuid"], "pages": pages}
        for _ in range(2):
            require(not native_check("lceda-pro", session, source), "ERC 未清零")
        return {"verified": True, "erc_rounds": 1, "readback": "ERC 二次复核通过", "drc_rounds": None}
    from m05_eda import readback
    pcb = state["pcb_preflight"]
    require(pcb.get("review_ready") is True, "缺 M05 已核对板号")
    uuid = pcb["handoff"]["M06"]["pcb_uuid"]
    before = readback("lceda-pro", session, uuid)
    if ticket["module"] == "M05":
        after = readback("lceda-pro", session, uuid)
        require(before["sha256"] == after["sha256"], "两次 PCB 回读不一致")
        return {"verified": True, "snapshot": after["sha256"], "erc_rounds": None, "drc_rounds": None}
    import m14
    require(root == ROOT, "流水线仅可在绑定的工程根目录执行")
    preflight_pipeline()
    script = project_file(root, args["script"], ".py")
    opts = SimpleNamespace(**{**args, "script": script}, example=False, client="lceda-pro", full=False,
                           screenshot=False)
    summary = m14.pipeline(opts, root / ".eda-master/local/m14" / script.stem, progress)
    require(summary.get("complete") and summary.get("drc") == 0, "M14 确认失效或 DRC 未清零")
    current = read_json(m14.m11.STATE)
    require(current.get("pipeline") == summary, "流水线与工程状态不一致")
    review = current["drc_review"]
    # 即使 M14 复用缓存，也重新读取当前板号、叠层和规则。
    after = readback("lceda-pro", session, uuid)
    require(after["sha256"] == before["sha256"], "网表、叠层或规则意外改变，须人工复核")
    return {"verified": True, "report": summary["report"], "erc_rounds": None,
            "drc_rounds": None if summary["events"][-1]["cached"] else len(review["rounds"])}


def check_transition(previous, current, before, after, module):
    """受托写入仅允许预期的流水线结果及由它生成的交接段。"""
    from workflow import describe, render_handoff
    if digest(previous) == digest(current):
        require(before == after, "交接备忘在执行中变化")
        return
    require(module == "M14", "状态并发变化，不采信执行结果")
    summary = current.get("pipeline") or {}
    require(summary.get("complete") is True and type(summary.get("drc")) is int
            and summary["drc"] == 0, "M14 状态未完成")
    require(summary.get("next") in ("M11","M12"), "M14 后继无效")
    plan = describe({}, "M14", summary, True, summary["next"])
    require(all(current.get(k) == plan[k] for k in ("active_module","workflow","stage")),
            "M14 状态与交接不符")
    keys = {"layout","routing","finishing","drc_review","release","pipeline",
            "stage", "active_module", "updated_at", "workflow", "s8_rules"}
    if previous.get("release") != current.get("release"):
        for key in ("closeout", "final_commit_ref", "project_baseline_commit"):
            require(key not in current, "交付变化后仍保留旧收尾")
            keys.add(key)

    def protected(obj):
        result = {k:v for k,v in obj.items() if k not in keys}
        result["module_results"] = {k:v for k,v in obj.get("module_results",{}).items() if k!="M16"}
        result["triggered_modules"] = sorted(set(obj.get("triggered_modules",[]))-{"M16"})
        return digest(result)
    require(protected(current) == protected(previous), "状态并发变化，不采信执行结果")
    expected = render_handoff(before, plan["workflow"])
    require(after == expected, "交接备忘在执行中变化，暂停采信")


def run_locked(root, name, approval, progress=print, channel="local"):
    ticket, state, info = prepare(root, name)
    require(info["approval"] == approval and ticket["channel"] == channel, "确认、交接、通道或输入已变化")
    events = []

    def audit(client, args):
        command = " ".join(args[:2]) if args[0] in ("doc", "session") else args[0]
        require(client == "lceda-pro" and command in ticket["commands"], "命令不在白名单")
        if command == "invoke":
            require(any(e["name"] == "doc api" and e["ok"] for e in events), "须先查 API")
        event = {"name": command, "ok": False}
        events.append(event)
        return event

    note = root / ".eda-master/handoff.md"
    before = note.read_text(encoding="utf8")
    require(digest(before.removeprefix("\ufeff")) == info["handoff"], "交接备忘在执行前变化")
    progress(f"{ticket['module']} · {ticket['agent']} · pcb-skill v{info['skill_version']}")
    handle = m01.CLI_AUDIT.set(audit)
    try:
        result = perform(root, ticket, state, progress)
        require(result.get("verified") and events and events[-1] == {"name": "invoke", "ok": True},
                "缺少末次 CLI 回读")
    except Exception as exc:
        reason = str(exc)[:250] if isinstance(exc, ValueError) else type(exc).__name__
        result = {"verified": False, "reason": reason, "options": RETRY}
    finally:
        m01.CLI_AUDIT.reset(handle)
    current = read_json(root / ".eda-master/state.json")
    handoff = note.read_text(encoding="utf8")
    check_transition(state, current, before, handoff, ticket["module"])
    row = {k: ticket[k] for k in ("id", "module", "agent", "entry", "channel")}
    row.update(status="已回读" if result["verified"] else "暂停", approval=approval,
               baseline=digest(state["requirements_baseline"]), skill_version=info["skill_version"])
    previous = evaluation(state)
    if state["rigor_level"] != "L1":
        usage = ticket.get("usage") or [len(json.dumps([ticket, result], ensure_ascii=False).encode())]
        calls = len(events)
        success = sum(e["ok"] for e in events)
        switch = bool(previous and previous[-1]["module"] != ticket["module"])
        compliant = bool(switch and f"S9 {previous[-1]['id']} {previous[-1]['module']} " in handoff)
        row.update(vendor=ticket["vendor"], model=ticket["model"],
                   calls=calls, failures=calls-success, success_rate=success/calls if calls else None,
                   switches=int(switch), compliance=int(compliant) if switch else None,
                   erc_rounds=result.get("erc_rounds"), drc_rounds=result.get("drc_rounds"),
                   interventions=ticket["interventions"], tokens=sum((n+3)//4 for n in usage),
                   estimate="GA 调用字节" if ticket.get("usage") else "仅任务单与结果字节")
    folder = root / ".eda-master/local/s9" / approval
    folder.mkdir(parents=True, exist_ok=True)
    lines = ["# GA 流水线报告", "", f"{row['id']} · {row['module']} · {row['agent']} · {row['status']}"]
    if "tokens" in row:
        lines += ["", f"估算 token {row['tokens']}（{row['estimate']}，逐次除以 4 向上取整）。"]
    if not result["verified"]:
        lines += ["", result["reason"], "", *RETRY]
    (folder / "Report.md").write_text("\n".join(lines)+"\n", encoding="utf8")
    row["report"] = (folder / "Report.md").relative_to(root).as_posix()
    replace_json(folder / "result.json", {"task": row, "result": result, "calls": events})
    tasks = current.get("s9", {}).get("tasks", [])
    updated = dict(current, s9={**current.get("s9", {}), "tasks": [*tasks, row],
                                "last_verified": result["verified"]})
    from workflow import persist
    appended = handoff.rstrip()+f"\n\nS9 {row['id']} {row['module']} {row['status']} · {row['report']}\n"
    persist(root, current, updated, handoff=(handoff, appended))
    return {"task": row, "result": result}


def execute(root, name, approval):
    folder = root / ".eda-master/local/m13"
    folder.mkdir(parents=True, exist_ok=True)
    with writer(folder):
        return run_locked(root, name, approval)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--ticket", required=True)
    parser.add_argument("--run")
    args = parser.parse_args()
    if not args.run:
        print(json.dumps(prepare(ROOT, args.ticket)[2], ensure_ascii=False, indent=2))
        return 0
    result = execute(ROOT, args.ticket, args.run)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["result"]["verified"] else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, TypeError, KeyError, AttributeError, subprocess.SubprocessError) as exc:
        raise SystemExit("S9 暂停 " + str(exc) + " · " + " / ".join(RETRY)) from exc
