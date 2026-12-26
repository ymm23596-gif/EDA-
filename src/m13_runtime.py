"""M13 本地执行边界、阶段快照及通道状态机。"""

import interactions as qa
import hmac
import controller
import json
import os
import re
import secrets
import sqlite3
import subprocess
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from m01 import ROOT
from m02 import read_json
from m10 import digest, file_digest
from m11 import jsonfile

LOCAL = ROOT / ".eda-master/local/m13"
LABEL = "状态参考·非验收证据"
ACTIONS = {"动工", "导出", "批量", "大动作", "只读检查"}
SERVICES = ("eda-client", "bridge", "clawbot")


@contextmanager
def writer(directory):
    """两端必须使用同一支持原子 mkdir 的工程共享目录。"""
    if os.environ.get("EDA_SHARED_LOCK"):
        directory = Path(os.environ["EDA_SHARED_LOCK"]).resolve(strict=True)
    lock = directory / "writer.lock"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise ValueError("工程已有写会话，需先核实占用者") from exc
    owner = lock / "owner"
    try:
        key = secrets.token_hex(32)
        owner.write_text(key, encoding="ascii")
        yield key
    finally:
        owner.unlink(missing_ok=True)
        lock.rmdir()


@contextmanager
def write_session(directory=LOCAL):
    """独立入口持锁，M13 串行子命令只沿用其父进程的有效租约。"""
    directory.mkdir(parents=True, exist_ok=True)
    owner = Path(os.environ.get("EDA_SHARED_LOCK") or directory) / "writer.lock/owner"
    delegated = os.environ.get("EDA_M13_OWNER")
    if delegated:
        if not owner.is_file() or not hmac.compare_digest(owner.read_text(encoding="ascii"), delegated):
            raise ValueError("受托写会话失效")
        yield
    else:
        with writer(directory):
            yield


def stage_context(root, module):
    state = read_json(root / ".eda-master/state.json")
    notes = (root / ".eda-master/handoff.md").read_text(encoding="utf8")
    current = [p for p in notes.split("\n\n") if p.startswith(module + " ")]
    return {"state": state, "handoff": "\n".join(current)}


def plan(root):
    engine = controller.engine_digest(root)
    record = read_json(root / ".eda-master/local/m13/plan.json")
    if not record["stages"] or not record["version"]:
        raise ValueError("未配置任务及版本")
    stages = []
    for stage in record["stages"]:
        module = stage["module"]
        if "s9_ticket" in stage:
            from s9 import prepare
            if len(record["stages"]) != 1 or set(stage) != {"module", "s9_ticket"}:
                raise ValueError("S9 按单模块逐单确认，不可附带额外参数")
            ticket, _, info = prepare(root, stage["s9_ticket"])
            if ticket["module"] != module or ticket["channel"] != "clawbot":
                raise ValueError("S9 模块或通道与任务单不符")
            stages.append({"module": module, "action": "S9 " + info["operation"] + " " + ticket["id"],
                           "s9_ticket": stage["s9_ticket"], "phase": info["approval"], "cache": False})
            continue
        if (
            not re.fullmatch(r"M(?:0[1-9]|1[0-2]|14)", module)
            or stage["action"] not in ACTIONS
        ):
            raise ValueError("模块或动作不在白名单")
        script = root / "src" / (module.lower() + ".py")
        if not script.is_file() or not script.resolve().is_relative_to(root / "src"):
            raise ValueError("模块未集成")
        args = stage["args"]
        if not isinstance(args, list) or not all(isinstance(x, str) for x in args):
            raise ValueError("参数必须是本地预设字符串列表")
        if any(
            x.split("=",1)[0] in ("--publish", "--finalize", "--panel", "--client")
            or ("=" in x and (Path(x.split("=",1)[1]).is_absolute() or ".." in Path(x.split("=",1)[1]).parts))
            or Path(x).is_absolute()
            or ".." in Path(x).parts
            for x in args
        ):
            raise ValueError("计划含越界参数或需人工处理的操作")
        inputs = {}
        names=stage["inputs"]
        if not isinstance(names,list) or not all(isinstance(n,str) and n for n in names) or len(set(names))!=len(names):
            raise ValueError("输入清单须为不重复的文件列表")
        for name in names:
            p = (root / name).resolve()
            if (
                not p.is_relative_to(root)
                or (
                    p.suffix.lower() != ".json"
                    and not (module == "M14" and p.match("build-*-authoring.py"))
                )
                or not p.is_file()
            ):
                raise ValueError("只读取工作区内登记的 JSON 输入")
            inputs[name] = file_digest(p)
        if module == "M14":
            from m14_author import declaration

            for arg in args:
                if arg.endswith(".py"):
                    if arg not in inputs:
                        raise ValueError("M14 声明未登记")
                    board, _ = declaration(root / arg)
                    if not set(board["inputs"].values()) <= inputs.keys():
                        raise ValueError("M14 交接输入未完整登记")
        if any(x.lower().endswith(".json") and x not in inputs for x in args):
            raise ValueError("输入文件未纳入指纹")
        readonly = (
            module == "M12" and args == ["--audit"] and stage["action"] == "只读检查"
        )
        if stage["action"] == "只读检查" and not readonly:
            raise ValueError("仅开放明确的只读审查缓存")
        phase = digest([record["version"], stage, inputs, file_digest(script), engine,
                        controller.audit_digest(root) if readonly else None])
        stages.append(
            {
                "module": module,
                "action": stage["action"],
                "args": args,
                "phase": phase,
                "cache": readonly,
            }
        )
    return stages


def binding(root):
    stages = plan(root)
    return digest(
        [
            stages,
            file_digest(root / ".eda-master/state.json"),
            file_digest(root / ".eda-master/handoff.md"),
        ]
    )


@contextmanager
def store(local):
    local.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(local / "control.sqlite3", timeout=5)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS control(id INTEGER PRIMARY KEY, body TEXT)"
        )
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT body FROM control WHERE id=1").fetchone()
        data = controller.loads(row[0]) if row else {"status": "空闲", "cache": {}}
        yield data
        db.execute("INSERT OR REPLACE INTO control VALUES (1,?)", (json.dumps(data),))


def authenticate(event, config):
    for field in ("token", "account", "sender"):
        expected = config.get(field)
        actual = event.get(field)
        if (
            not expected
            or not isinstance(actual, str)
            or not hmac.compare_digest(actual.encode(), expected.encode())
        ):
            raise ValueError("通道身份未通过")
    if len(config["token"]) < 32 or event.get("channel") != "openclaw-weixin":
        raise ValueError("令牌或通道无效")


def command(event, config, root=ROOT):
    authenticate(event, config)
    local = root / ".eda-master/local/m13"
    text = event["text"].strip()
    with store(local) as data:
        if text == "查状态":
            code = secrets.token_hex(5)
            data["echo"] = [code, time.time() + 300]
            return data["status"] + "。双向测试请回复 /eda 查状态 " + code
        if text.startswith("查状态 "):
            code, expiry = data.get("echo", ["", 0])
            if text != "查状态 " + code or expiry < time.time():
                raise ValueError("无效回执")
            data.pop("echo")
            data["channel"] = digest(
                [config["account"], config["sender"], config["token"]]
            )
            data["verified_at"] = time.time()
            return "通道双向测试通过"
        if text == "暂停":
            data.pop("pending", None)
            data.pop("job", None)
            data["paused"] = True
            data["status"] = "当前步骤结束后暂停" if data.get("running") else "已暂停"
            return data["status"]
        if text == "截图":
            data["capture"] = True
            return "已请求本地截图，仅供状态参考"
        if data.get("running") or data.get("job"):
            raise ValueError("已有任务")
        if text == "触发流水线":
            token = secrets.token_hex(6)
            fingerprint = binding(root)
            data["pending"] = [token, time.time() + 300, fingerprint, digest(config)]
            scope = "、".join(x["module"] + " " + x["action"] for x in plan(root))
            return f"本次计划 {scope}。⭐ A 按计划执行  B 暂缓  C 取消  D 修改要求  E {qa.OPTION}（沿用本次已列计划）。回复 /eda 确认 {token} A（五分钟内）"
        match = re.fullmatch(r"确认 ([a-f0-9]{12}) ([ABCDE]|随便|我不知道|我不清楚)", text)
        if not match or "pending" not in data:
            raise ValueError("仅允许查状态、截图、触发流水线、暂停或有效确认")
        code, expiry, stamp, owner = data.pop("pending")
        if (
            code != match[1]
            or time.time() > expiry
            or stamp != binding(root)
            or owner != digest(config)
        ):
            raise ValueError("确认已过期或计划已变化")
        if match[2] in ("A","E") or qa.delegated(match[2]):
            data.update(job=stamp, paused=False, status="已确认，等待执行" if match[2]=="A" else qa.WARNING+" 本题采用已列计划，等待执行。")
        else:
            data["status"] = {"B": "已暂缓", "C": "已取消", "D": "等待本地修改计划"}[
                match[2]
            ]
        return data["status"]


def capture(local, reason, window="root", crop=None):
    if reason not in ("用户指令", "质量门禁"):
        raise ValueError("缺少截图触发依据")
    if not re.fullmatch(r"root|0x[0-9A-Fa-f]+", window):
        raise ValueError("需要 X11 窗口 ID")
    options = ["import", "-window", window]
    if crop:
        if not re.fullmatch(r"[1-9]\d{0,3}x[1-9]\d{0,3}\+\d{1,4}\+\d{1,4}", crop):
            raise ValueError("裁剪区域须为 WxH+X+Y")
        options.extend(["-crop", crop, "+repage"])
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    folder = local / "screens"
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as tmp:
        draft = Path(tmp) / "view"
        draft.mkdir()
        png = draft / "Screen.png"
        subprocess.run([*options, str(png)], check=True, timeout=20)
        if not png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("截图无效")
        subprocess.run(
            ["identify", "-regard-warnings", str(png)],
            check=True,
            timeout=10,
            stdout=subprocess.DEVNULL,
        )
        info = {
            "timestamp": stamp,
            "directory": stamp + "-" + secrets.token_hex(6),
            "reason": reason,
            "purpose": LABEL,
            "window": window,
            "crop": crop,
            "sha256": file_digest(png),
        }
        jsonfile(draft / "Manifest.json", info)
        draft.rename(folder / info["directory"])
    return info
