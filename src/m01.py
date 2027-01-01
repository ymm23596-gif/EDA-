"""M01 的本地入口。状态读自仓库，个人条目仅保存在本机。"""

import argparse
from contextvars import ContextVar
from contextlib import closing
import controller
import json
from pathlib import Path
import sqlite3
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
KINDS = ("knowledge", "dna", "blacklist")
CLI_AUDIT = ContextVar("cli_audit", default=None)


def knowledge(root, action, kind, item_id=None, content=None):
    database = root / ".eda-master/local/knowledge.sqlite3"
    if action == "list" and not database.exists():
        return []
    if action in ("add", "edit") and not (content and content.strip()):
        raise ValueError("条目内容不能为空")
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.row_factory = sqlite3.Row
        connection.execute(
            "CREATE TABLE IF NOT EXISTS entries "
            "(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, content TEXT NOT NULL)"
        )
        if action == "list":
            rows = connection.execute(
                "SELECT id, content FROM entries WHERE kind=? ORDER BY id", (kind,)
            )
            return [dict(row) for row in rows]
        if action == "add":
            cursor = connection.execute(
                "INSERT INTO entries(kind,content) VALUES (?,?)", (kind, content.strip())
            )
            return {"id": cursor.lastrowid, "kind": kind}
        if action == "edit":
            cursor = connection.execute(
                "UPDATE entries SET content=? WHERE id=? AND kind=?", (content.strip(), item_id, kind)
            )
        elif action == "delete":
            cursor = connection.execute("DELETE FROM entries WHERE id=? AND kind=?", (item_id, kind))
        else:
            raise ValueError("未知的知识库操作")
        if cursor.rowcount != 1:
            raise ValueError("指定类别中找不到该编号")
        return {"id": item_id, "kind": kind}


def status(root):
    state = controller.loads((root / ".eda-master/state.json").read_text(encoding="utf-8-sig"))
    handoff = (root / ".eda-master/handoff.md").read_text(encoding="utf-8-sig")
    master_text = (root / "AGENTS.md").read_text(encoding="utf-8-sig")
    seed_line = next((s for s in master_text.splitlines() if s.startswith("■错误黑名单种子")), None)
    if not seed_line or not handoff.strip():
        raise ValueError("交接备忘或主控黑名单缺失")
    seeds = seed_line.split("：", 1)[1].split("。", 1)[0].split("/")
    from s1 import triggers
    safety = triggers(state)
    from s7 import status as security_status
    security = security_status(state)
    release = state.get("release", {})
    release_status = release.get("status")
    if release_status == "已导出" and not release.get("design_digest"):
        release_status = "交付缺少设计指纹，待重新核验"
    if release.get("design_digest"):
        from m11 import lineage
        if release["design_digest"] != lineage(state):
            release_status = "设计已变更，旧产物失效"
        elif release_status == "已导出":
            from m11 import check_receipt
            try:
                check_receipt(root, release, state)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                release_status = "发布包或登记不一致，待重新核验"
    skill_path = root / "skills/pcb-skill/current.json"
    skill = controller.loads(skill_path.read_text(encoding="utf8")) if skill_path.exists() else {}
    from s9 import scope
    ga = scope(state)
    checks = [item["content"] for item in knowledge(root, "list", "blacklist")]
    final_id = None
    if state.get("final_commit_ref") and (root / ".git").exists():
        ref = subprocess.run(["git", "rev-parse", "--short", "--verify", "--end-of-options",
                              state["final_commit_ref"]], cwd=root, capture_output=True, text=True)
        if ref.returncode == 0:
            final_id = ref.stdout.strip()
    import task_mode
    return {
        "task_control": dict(task_mode.status(root),warning=task_mode.DANGER),
        "controller": controller.overview(root),
        "stage": state["stage"],
        "workflow": state.get("workflow"),
        **({"S1": safety} if safety else {}),
        **({"S7": security} if security["mode"] != "未触发" else {}),
        "final_commit": final_id,
        "pcb_skill": {"version": skill.get("version", 0), "rules": skill.get("rules", [])},
        "startup": f"已加载 pcb-skill v{skill.get('version', 0)}，前置检查已挂载。",
        **({"S9": ga} if ga else {}),
        "preflight": list(dict.fromkeys(seeds + checks + skill.get("checks", []) + state.get("s8_rules", []))),
        "design_dna": knowledge(root, "list", "dna"),
        "rigor_level": state["rigor_level"],
        "collaboration_mode": state["collaboration_mode"],
        "hardware_case": state.get("hardware_case"),
        "release_status": release_status,
        "requirements_baseline": state["requirements_baseline"],
        "local_counts": {kind: len(knowledge(root, "list", kind)) for kind in KINDS},
        "blacklist_seeds": seeds,
        "handoff": handoff.strip(),
    }


def query(client, *args):
    audit = CLI_AUDIT.get()
    if audit is None:
        return _query(client, *args)
    event = audit(client, args)
    value = _query(client, *args)
    event["ok"] = True
    return value


def _query(client, *args):
    # 出错时不回显参数、客户端私有输出或内联工程内容。
    try:
        proc = subprocess.run([client, *args], capture_output=True, timeout=30,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                              encoding="utf-8-sig", errors="strict", check=True)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"EDA CLI {args[0]} 超时，请核对客户端状态和会话归属") from exc
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"EDA CLI {args[0]} 失败，退出码 {exc.returncode}，请检查桥接和权限") from exc
    reply = controller.loads(proc.stdout)
    if not isinstance(reply, dict) or reply.get("ok") is not True or "value" not in reply:
        raise ValueError("EDA CLI 调用失败或缺少回读值：" + args[0])
    return reply["value"]


def bridge_issues(bridge):
    if not isinstance(bridge, dict):
        return ["doctor 未返回对象"]
    if bridge.get("connected") is not True:
        return ["客户端未连接"]
    fields = {"versionMatch": "桥接版本不匹配或未确认", "resultChannel": "未确认结果回传通道"}
    return [reason for key, reason in fields.items() if bridge.get(key) is not True]


def sessions_by_id(rows):
    if not isinstance(rows, list):
        raise ValueError("CLI 会话清单异常")
    indexed = {}
    for row in rows:
        sid = row.get("sessionId") if isinstance(row, dict) else None
        if type(sid) not in (str, int) or not str(sid).strip() or str(sid) != str(sid).strip():
            raise ValueError("CLI 会话编号缺失或非法")
        if str(sid) in indexed:
            raise ValueError("CLI 会话编号重复，无法确认唯一归属")
        indexed[str(sid)] = row
    return indexed


def require_session(ask, client, session):
    if type(session) not in (str, int) or not str(session).strip():
        raise ValueError("缺少目标 CLI 会话")
    errors = bridge_issues(ask(client, "doctor"))
    if errors:
        raise ValueError("，".join(errors))
    row = sessions_by_id(ask(client, "session", "list")).get(str(session), {})
    if row.get("origin") != "cli" or row.get("status") != "alive":
        raise ValueError("未找到指定的活动 CLI 会话")


def probe(client):
    bridge = query(client, "doctor")
    problems = bridge_issues(bridge)
    if not isinstance(bridge, dict):
        bridge = {}
    sessions = []
    if not problems:
        try:
            sessions = list(sessions_by_id(query(client, "session", "list")).values())
        except ValueError as exc:
            problems.append(str(exc))
    return {
        "connected": bridge.get("connected") is True,
        "ready": not problems,
        "issues": problems,
        "result_channel": bridge.get("resultChannel") is True,
        "bridge_version": bridge.get("bridgeVersion"),
        "version_match": bridge.get("versionMatch") is True,
        "sessions": [{"origin": session.get("origin"), "status": session.get("status")}
                     for session in sessions],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    cmd.add_parser("status", help="读取交接、流程设置和任务前置检查")
    doctor = cmd.add_parser("doctor", help="只读回查 EDA 桥接与会话归属")
    doctor.add_argument("--client", default="lceda-pro", help="本机客户端名称或路径")
    doctor.add_argument("--self-test", action="store_true", help="复核接口并在独立空会话测试读回和查库")
    records = cmd.add_parser("knowledge", help="管理本机知识、设计偏好和新增黑名单")
    actions = records.add_subparsers(dest="action", required=True)
    for action in ("list", "add", "edit", "delete"):
        sub = actions.add_parser(action)
        sub.add_argument("kind", choices=KINDS)
        if action in ("edit", "delete"):
            sub.add_argument("id", type=int)
        if action in ("add", "edit"):
            sub.add_argument("content")
    args = parser.parse_args()
    if args.command == "status":
        result = status(ROOT)
    elif args.command == "doctor":
        result = probe(args.client)
        if args.self_test:
            from m01_check import diagnose
            result["self_test"] = diagnose(args.client, result)
    elif args.action == "list":
        result = knowledge(ROOT, args.action, args.kind, getattr(args, "id", None),
                           getattr(args, "content", None))
    else:
        from m13_runtime import write_session
        with write_session():
            result = knowledge(ROOT, args.action, args.kind, getattr(args, "id", None),
                               getattr(args, "content", None))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command == "doctor" and (not result["ready"] or
            args.self_test and not result["self_test"]["passed"]):
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
