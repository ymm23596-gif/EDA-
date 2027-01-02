"""桌面与宿主 Agent 共用入口。无在线模型回退，标准输入只接收数据。"""

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import component_index
import eda_mcp
import model_tools as mt
from model_tools import ROOT
from schematic_style import STYLES

CHIPS = ("C8T6", "ZET6")
SAMPLE = {
    "summary": "检查示例 R1 的两个引脚是否一致。",
    "questions": [],
    "tool": "pins",
    "arguments": {
        "schematic": {"R1": {"1": "VCC", "2": "OUT"}},
        "pcb": {"R1": {"1": "VCC", "2": "OUT"}},
    },
}
HOST = """请在 EDA 智绘大师仓库根目录使用你当前的模型。先读 AGENTS.md、skills/eda-master/SKILL.md。
执行 python -B -X utf8 src/eda_agent.py setup --mcp --eda。若仓库内有 .local/desktop/runtime/python.exe，优先用它代替 python。
仅在本机导入检查结果中 mcp.config 指向的文件，不能自动导入时直接用 CLI，不打印配置或索要密钥。
执行 python -B -X utf8 src/eda_agent.py catalog，按任务选择组成编号并查看对应规范。
将结构化提案通过标准输入送到 src/eda_agent.py review。需要桌面审核时加 --desktop。
本轮使用当前宿主，不发起额外模型请求。先确认需求和方案，任何绘制都要锁定目标副本并回读。
我的任务如下
"""
DEMO = {
    "summary": "在新副本上按标签画法重绘公开样板，保留 PCB。",
    "questions": [],
    "tool": "redraw",
    "arguments": {"chip": "C8T6", "style": STYLES[0]},
}


def pretty(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)


def catalog(selected=None):
    return component_index.build(ROOT, selected)


def setup(mcp=False, eda=False):
    out = {
        "python": sys.version.split()[0],
        "desktop": bool(importlib.util.find_spec("tkinter")),
        "cli": bool(shutil.which("lceda-pro")),
        "git": bool(shutil.which("git")),
        "components": len(catalog()),
        "local_tool": review(pretty(SAMPLE))["tool"],
        "model_requests": 0,
    }
    if mcp:
        try:
            path = eda_mcp.client_file(ROOT)
            if not path.exists():
                eda_mcp.create_config()
            out["mcp"] = {
                **eda_mcp.check_stdio(),
                "config": path.relative_to(ROOT).as_posix(),
            }
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            IndexError,
            subprocess.SubprocessError,
        ):
            out["mcp"] = {
                "passed": False,
                "reason": "检查已有配置的解释器、路径和权限。未覆盖文件，可先使用 CLI。",
            }
    if eda:
        import m01

        try:
            out["eda"] = m01.probe("lceda-pro")
        except (OSError, ValueError, subprocess.SubprocessError):
            out["eda"] = {
                "ready": False,
                "issues": ["请启动嘉立创 EDA 专业版并检查 CLI 及桥接权限。"],
            }
    return out


def prompt(module, task):
    return (
        mt.prompt(module, task)
        + """
另有 redraw 提案，仅在用户明确指定公开 STM32 样板和画法时可选，参数只能为 chip 和 style。
chip 只可选 C8T6 或 ZET6，style 只可选 标签画法、传统画法、标签画法+传统画法 或 随便。
只在新副本重绘原理图，保留原 PCB。提案不等于执行，禁止附带路径、代码或授权字段。
新建开发板或艺板还可返回 tool="design"，arguments 仅含 text 一句规范需求，questions 必须为空。
可用 STM32F103C8T6、STM32F103ZET6、ESP32 的按键或闪灯模板，或金字塔、行星艺板。
用户明确要其它主题的艺板时，可创作原创线稿。text 为“艺板线稿”后接 JSON 数组，每段 [x1,y1,x2,y2,宽度]。
左上为原点，单位 mm，x 在 2 至 78，y 在 2 至 48，宽 0.16 至 1.5，最多 400 段，仅装饰丝印。
示例为“ESP32 开发板，LED 每 300ms 闪烁”。保留需求中的电流和数量，不能丢弃未支持的要求，缺项则提问。"""
    )


def review(text):
    if len(text) > 500000:
        raise ValueError("输入超过 50 万字符")
    data = mt.decode(text)
    if isinstance(data, dict) and data.get("tool") == "design":
        from onepass import plan

        mt.obj(data, ("summary", "questions", "tool", "arguments"))
        args = data["arguments"]
        mt.obj(args, ("text",))
        if not isinstance(args["text"], str) or data["questions"] != []:
            raise ValueError("设计提案有待确认项")
        proposal = plan(args["text"])
        proposal.pop("approval")
        result = mt.answer(pretty(dict(data, tool="none", arguments={})))
        return dict(
            result, tool="design", model_supplied_arguments=args, local_result=proposal
        )
    if isinstance(data, dict) and data.get("tool") == "redraw":
        mt.obj(data, ("summary", "questions", "tool", "arguments"))
        a = data["arguments"]
        mt.obj(a, ("chip", "style"))
        if (
            a["chip"] not in CHIPS
            or a["style"] not in STYLES[:4]
            or data["questions"] != []
        ):
            raise ValueError("需选定公开样板、画法并解决待问项，不能传入其它操作")
        result = mt.answer(pretty(dict(data, tool="none", arguments={})))
        return dict(
            result,
            tool="redraw",
            model_supplied_arguments=a,
            local_result={
                "target": "STM32F103" + a["chip"],
                "style": a["style"],
                "status": "待电脑端确认，尚未写入",
            },
        )
    return mt.answer(text)


def bind_design(review, task):
    if review.get("tool") == "design":
        from onepass import parse

        if review["local_result"]["spec"].get("theme") == "vector":
            if "艺板" not in task or any(
                word in task for word in ("供电", "烧录", "下单", "电路", "接线")
            ):
                raise ValueError("仅限明确的装饰艺板任务")
            return review
        if parse(task) != review["local_result"]["spec"]:
            raise ValueError("提案改变了原需求中的参数或范围，停止交接")
    return review


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("--mcp", action="store_true")
    s.add_argument("--eda", action="store_true")
    sub.add_parser("catalog").add_argument("parts", nargs="*")
    sub.add_parser("example").add_argument("--redraw", action="store_true")
    sub.add_parser("prompt").add_argument("module", choices=mt.MODULES)
    sub.add_parser("review").add_argument("--desktop", action="store_true")
    args = p.parse_args()
    if args.cmd == "setup":
        value = setup(args.mcp, args.eda)
        print(pretty(value))
        return int(
            not (
                value.get("mcp", {}).get("passed", True)
                and value.get("eda", {}).get("ready", True)
            )
        )
    if args.cmd == "catalog":
        value = catalog(args.parts or None)
    elif args.cmd == "example":
        value = DEMO if args.redraw else SAMPLE
    elif args.cmd == "prompt":
        print(prompt(args.module, sys.stdin.read(12001)))
        return 0
    else:
        text = sys.stdin.read(500001)
        value = review(text)
        if args.desktop:
            from eda_desktop import main as launch

            return launch(text)
    print(pretty(value))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        RuntimeError,
        RecursionError,
        IndexError,
        AttributeError,
    ):
        sys.exit("未完成。请检查模块、JSON 结构、本地依赖与权限。未执行工程操作。")
