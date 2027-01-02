"""本地工作台的操作边界。网络发送、原生写入必须分别由桌面显式调用。"""

import importlib.util
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import controller
import eda_agent
import model_api
from eda_agent import ROOT
from review_copy import workspace, plain


def example(code):
    """读取公开合成案例中所选工具的最小数据，供离线修改和复算。"""
    import workbench as w

    if code not in w.GROUPS and code not in w.STANDALONE:
        raise ValueError("请选择工具组或独立工具")
    key = w.ORIGINAL.get(code, (None, code))[1]
    for name, (children, _) in w.LEGACY.items():
        if code in children:
            key = name
    source = controller.read_json(ROOT / "tests/case-110-century/input.json")
    return {
        "summary": "合成输入示范，仅供复算",
        "questions": [],
        "tool": "workbench",
        "arguments": {
            "revision": "DEMO",
            "tools": [code],
            "data": {key: source["data"][key]},
        },
    }


def dependencies():
    for pkg, folder in (("shapely", "m06-deps"), ("yaml", "s9-deps")):
        path = ROOT / ".local" / folder
        if importlib.util.find_spec(pkg) is None and path.is_dir():
            plain(path)
            sys.path.append(str(path))


def model_job(provider, model, base, question, module):
    base = base.strip() or None
    if provider not in model_api.PROVIDERS:
        raise ValueError("请先选择平台")
    url = model_api.endpoint(provider, model, base)
    return (provider, model, base, url, eda_agent.prompt(module, question))


def request(job, secret):
    provider, model, base, url, prompt = job
    if url != model_api.endpoint(provider, model, base):
        raise ValueError("请求目标已改变")
    if secret and secret in prompt:
        raise ValueError("请先从任务中移除密钥")
    session = (model_api.endpoint(provider, "check", base), secret) if secret else None
    text, reported = model_api.send(provider, model, prompt, base, session=session)
    return {
        "platform": provider,
        "model": reported or model,
        "proposal": eda_agent.bind_design(eda_agent.review(text),
            prompt.partition("\n用户问题\n")[2].partition("\n另有 redraw 提案")[0]),
    }


def local_copy(value, root=ROOT):
    base = workspace(root)
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    if ".." in path.parts or not path.is_relative_to(base) or path.parent == base:
        raise ValueError("只接受 .local 下独立子目录内的文件")
    for p in path.relative_to(base).parents:
        plain(base / p)
    info = plain(path)
    if (
        not path.is_file()
        or info.st_nlink != 1
        or not path.resolve(strict=True).is_relative_to(base)
    ):
        raise ValueError("文件必须是本地独立副本")
    return path.resolve(strict=True)


def bind_sessions(rows, pcb, sch, root=ROOT):
    if not (pcb and sch):
        raise ValueError("请选择专用 CLI 会话")
    targets = []
    for key in (pcb, sch):
        row = rows.get(key, {})
        value = row.get("path")
        if (
            row.get("origin") != "cli"
            or row.get("status") != "alive"
            or not value
            or not Path(value).is_absolute()
        ):
            raise ValueError("请提供活动的本地 CLI 工程会话，不能绑定用户窗口")
        target = local_copy(value, root)
        if target.suffix.lower() not in {".eprj2", ".eprj3"}:
            raise ValueError("仅接受专业版工程副本")
        targets.append(target)
    if targets[0] != targets[1]:
        raise ValueError("原理图与 PCB 未指向同一副本")
    return targets[0]


def authoring(script, pcb, sch, nc=None, write=None, progress=print):
    import client_audit as ca
    import m14

    path = local_copy(script)
    if not re.fullmatch(r"build-[\w-]+-authoring\.py", path.name):
        raise ValueError("请选择 build-板名-authoring.py 声明")
    with ca.write_session():
        target = bind_sessions(ca.active(), pcb, sch)
        board, _ = m14.declaration(path)
        if board["data_kind"] != "project":
            raise ValueError("请提供正式工程声明，测试样例不能写入")
        if m14.input_data(board, "build")["release"].get("selections"):
            raise ValueError("桌面绘图只接收空导出清单。生产资料请单独通过 M11 确认。")
        args = SimpleNamespace(
            example=False,
            client=ca.CLIENT,
            script=path,
            full=False,
            confirm_nc=nc,
            confirm_write=write,
            session=pcb,
            schematic_session=sch,
        )
        out = ROOT / ".eda-master/local/m14" / path.stem
        result = m14.pipeline(args, out, progress)
        if "approval" in result:
            result["checklist"] = controller.read_json(out / "autoNC.json")
        return {**result, "target": target.relative_to(ROOT).as_posix()}
