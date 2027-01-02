"""桌面窗口的本地操作。宿主串行分发消息，确认票据只在当前窗口存活。"""

import hashlib
import os
import re
import secrets
import stat
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import controller
import desktop_engine as engine
import eda_agent as agent
import eda_native as native
import model_api
from eda_agent import ROOT
from review_copy import plain

FIELDS = {
    "init": "",
    "recent": "",
    "prompt": "module task",
    "review": "text",
    "component": "code",
    "setup": "target",
    "clear": "target",
    "model_preview": "provider model base task module",
    "model_send": "ticket secret",
    "board_preview": "chip style rules",
    "board_run": "ticket",
    "design_preview": "text job mode image",
    "design_run": "ticket",
    "design_undo": "job version",
    "design_swap": "job text",
    "pipeline": "script pcb sch ticket",
}


def _count(n):
    if type(n) is not int or not 0 <= n <= 2**53 - 1:
        raise ValueError("历史计数无效")
    return n


def _historical_row(root, folder):
    """只从固定目录读取有限的报告字段。禁止信任报告中的路径。"""
    if not stat.S_ISDIR(plain(folder).st_mode):
        return None
    path = folder / "review.json"
    info = plain(path)
    limit = 512 * 1024
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
        return None
    if path.resolve(strict=True) != path:
        return None
    with path.open("rb") as f:
        opened = os.fstat(f.fileno())
        if not os.path.samestat(info, opened) or opened.st_nlink != 1:
            return None
        raw = f.read(limit + 1)
    if len(raw) != info.st_size:
        return None
    report = controller.loads(raw.decode("utf-8-sig"))
    names = {
        (folder / "project" / ("STM32F103" + c + ".eprj3"))
        .relative_to(root)
        .as_posix(): c
        for c in agent.CHIPS
    }
    project = report["project"]
    chip = names[project]
    review = report["review"]
    erc = review["erc"]
    if not isinstance(erc, dict) or type(review["clear"]) is not bool:
        return None
    errors = _count(sum(_count(n) for n in erc.values()))
    drc = _count(review["drc_count"])
    rats = _count(review["ratlines"])
    return {
        "chip": chip,
        "project": project,
        "time": datetime.fromtimestamp(info.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        "clear": report.get("source_unchanged") is True
        and review["clear"]
        and not (errors or drc or rats or review.get("pending")),
        "erc": errors,
        "drc": drc,
        "ratlines": rats,
        "components": _count(review["components"]),
        "endpoints": _count(review["endpoints"]),
    }


def recent():
    """仅列出有历史报告的样板副本，不代表当前工程状态。"""
    local = ROOT / ".local"
    try:
        if (
            not stat.S_ISDIR(plain(local).st_mode)
            or local.resolve(strict=True) != local
        ):
            return []
        folders = [
            p for p in local.iterdir() if re.fullmatch("board-[a-z0-9_-]{1,64}", p.name)
        ]
    except (OSError, ValueError, RuntimeError):
        return []
    rows = []
    for folder in folders:
        try:
            row = _historical_row(ROOT, folder)
            if row:
                rows.append(row)
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, OverflowError):
            # 缺失、损坏和链接文件均不作为通过记录，也不影响其他副本。
            continue
    return sorted(rows, key=lambda r: r["time"], reverse=True)[:12]


def _component(code):
    agent.catalog([code])  # 编号必须在本机完整索引内，不能用任意参数拼接命令。
    command = (
        ".local/desktop/runtime/python.exe"
        if (ROOT / ".local/desktop/runtime/python.exe").is_file()
        else "python"
    )
    return {
        "text": agent.mt.module_text(code) if code in agent.mt.MODULES else "",
        "example": engine.example(code) if code.startswith(("G", "T")) else None,
        "command": f"{command} -B -X utf8 src/checkup.py --isolated --parts {code}",
    }


def _binding(script, pcb, sch):
    if not all(
        re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}", value) for value in (pcb, sch)
    ):
        raise ValueError("请填写有效的两个 CLI 会话 ID")
    if not re.fullmatch(r"build-[\w-]+-authoring\.py", Path(script).name):
        raise ValueError("请选择 build-板名-authoring.py 声明文件")
    path = engine.local_copy(script, ROOT)
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return path, pcb, sch, digest


class Actions:
    def __init__(self, incoming=None):
        self.incoming = incoming or ""
        self._pending = {}

    def _offer(self, scope, payload, response):
        ticket = secrets.token_hex(32)
        self._pending[scope] = (ticket, payload)
        return dict(response, ticket=ticket)

    def _consume(self, scope, ticket):
        saved = self._pending.pop(scope, None)
        if (
            not saved
            or not ticket.isascii()
            or not secrets.compare_digest(saved[0], ticket)
        ):
            raise ValueError("确认已失效，请重新预览")
        return saved[1]

    def call(self, action, args, progress=print):
        if not isinstance(action, str) or action not in FIELDS:
            raise ValueError("未开放的桌面操作")
        # 即使新预览失败，也不允许复用此前预览的目标。
        if action in ("model_preview", "board_preview", "design_preview"):
            self._pending.pop(action.split("_")[0], None)
        agent.mt.obj(args, FIELDS[action].split())
        for k, v in args.items():
            if k == "style" and v is None:
                continue
            if k == "rules" and (v is None or isinstance(v, dict)):
                continue
            if k == "rules" or not isinstance(v, str) or "\0" in v or len(v) > 500000:
                raise ValueError("请检查本次操作的参数类型和长度")
        if action.startswith("design_"):
            import onepass
            import base64

            if action == "design_swap":
                return onepass.proposal(args["job"], args["text"])
            if action == "design_undo":
                return onepass.undo(args["job"], args["version"])
            if action == "design_preview":
                if args["mode"] not in ("native", "local"):
                    raise ValueError("未知模式")
                photo = None
                if args["image"]:
                    data = base64.b64decode(args["image"], validate=True)
                    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                        raise ValueError("图片无效")
                    photo = data
                params = dict(
                    text=args["text"],
                    job=args["job"],
                    native=args["mode"] == "native",
                    photo=photo,
                )
                offer = onepass.plan(**params)
                return self._offer(
                    "design", dict(**params, approval=offer["approval"]), offer
                )
            result = onepass.build(
                **self._consume("design", args["ticket"]), progress=progress
            )
            root = Path(result["path"])
            result["images"] = {
                name: base64.b64encode((root / name).read_bytes()).decode()
                for name in ("sch1.png", "sch2.png", "pcb.png", "proof.png")
                if (root / name).is_file()
            }
            return result
        if action == "init":
            return {
                "catalog": agent.catalog(),
                "modules": list(agent.mt.MODULES),
                "providers": [
                    {"id": key, "name": p.name, "env": p.key}
                    for key, p in model_api.PROVIDERS.items()
                ],
                "chips": list(agent.CHIPS),
                "styles": list(agent.STYLES),
                "host": agent.HOST,
                "incoming": self.incoming,
                "sample": deepcopy(agent.SAMPLE),
                "demo": deepcopy(agent.DEMO),
                "version": agent.mt.VERSION,
            }
        if action == "recent":
            return recent()
        if action == "component":
            return _component(args["code"])
        if action == "review":
            return agent.review(args["text"])
        if action == "prompt":
            return agent.prompt(args["module"], args["task"])
        if action == "setup":
            target = args["target"]
            if target not in ("mcp", "eda"):
                raise ValueError("请指定 MCP 或 EDA")
            return agent.setup(mcp=target == "mcp", eda=target == "eda")
        if action == "clear":
            target = args["target"]
            if target not in ("model", "board", "pipeline"):
                raise ValueError("操作类型无效")
            self._pending.pop(target, None)
            return {"cleared": True}
        if action == "model_preview":
            job = engine.model_job(
                args["provider"],
                args["model"].strip(),
                args["base"],
                args["task"],
                args["module"],
            )
            return self._offer(
                "model", job, {"url": job[3], "prompt": job[4], "model": job[1]}
            )
        if action == "model_send":
            job = self._consume("model", args["ticket"])
            secret = args["secret"]
            if secret and (job[0] == "ollama" or secret in job[3] or secret in job[4]):
                raise ValueError("请检查密钥栏，确保请求地址和正文不含凭据")
            return engine.request(job, secret)
        if action == "board_preview":
            chip, style, rules = args["chip"], args["style"], deepcopy(args["rules"])
            if chip not in agent.CHIPS or (
                style is not None and style not in agent.STYLES
            ):
                raise ValueError("请选择公开样板和原理图画法")
            if rules and style != "其它":
                raise ValueError("请先选择其它画法，再指定规则")
            preview = native.preview(chip, style, rules)
            return self._offer(
                "board", (chip, preview["approval"], style, rules), preview
            )
        if action == "board_run":
            job = self._consume("board", args["ticket"])
            return native.execute(*job, progress=progress)
        if action == "pipeline":
            return self._pipeline(progress=progress, **args)
        raise ValueError("操作不可用")

    def _pipeline(self, script, pcb, sch, ticket, progress):
        prior = self._consume("pipeline", ticket) if ticket else None
        self._pending.pop("pipeline", None)
        binding = _binding(script, pcb, sch)
        nc = write = None
        if prior:
            expected, nc, write = prior
            if binding != expected:
                raise ValueError("会话或声明已变化，请重新检查")
        data = engine.authoring(script, pcb, sch, nc, write, progress)
        if data["complete"] is False and ("approval" in data or "write_plan" in data):
            payload = binding, data.get("approval", nc), data.get("write_plan")
            return self._offer("pipeline", payload, data)
        return data
