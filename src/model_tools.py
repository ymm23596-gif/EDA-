"""所有宿主共用的无写入入口。模型只可操作调用者传入的内存数据。"""

import json
import re
from pathlib import Path

import controller
import interactions
import parts_table
import schematic_style
from m05 import estimate

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.20.0"
MODULES = ("M00", *controller.MODULES, *controller.PACKS)
POLICY = (
    """你是 EDA 智绘大师的规划助手。当前阶段仅规划、解释或请求本地核对。不得声称已操作工程、通过实测或代替用户授权。
每次提问给出随便选项。"""
    + interactions.WARNING
    + """
只处理用户要求的模块。手册先于绘图，用户选择画法后才能落笔，ERC 清零再转 PCB，DRC 清零和用户勾选后才可发布。
不得要求凭据或上传工程。对不足的证据标注待确认。
随时接受「全自动模式」，先说明误判、返工及打样损失风险，本任务普通问题由 AI 自决并解释依据，不代授权。收到退出、关闭、结束或停止全自动模式就立即恢复逐题确认，任务完结自动退出。简单电路在选型时询问插件、贴片、混合、随便或其它，复杂电路直接核对封装。设计全部完成后才分别提供校验和仿真。发现设计问题后提供同步修改原理图和 PCB 的选择，全自动时按保护原件的 ECO 流程处理；无实测证据不得承诺打板成功。"""
)


def module_text(code):
    if code not in MODULES:
        raise ValueError("模块编号无效")
    if code == "M00":
        return POLICY + "\n可用模块 " + ", ".join(MODULES)
    path = ROOT / "modules" / (code + ".md")
    if not path.resolve().is_relative_to(ROOT / "modules") or path.is_symlink():
        raise ValueError("模块位置异常")
    return POLICY + "\n" + path.read_text(encoding="utf-8-sig")


def obj(data, keys):
    if not isinstance(data, dict) or data.keys() != set(keys):
        raise ValueError("参数缺失或含未允许的字段")


def pinmap(data):
    if not isinstance(data, dict) or not data or len(data) > 10000:
        raise ValueError("缺少逐脚连接数据")
    for ref, row in data.items():
        if (
            not isinstance(ref, str)
            or not ref.strip()
            or not isinstance(row, dict)
            or not row
        ):
            raise ValueError("缺少位号或引脚")
        if any(
            not isinstance(k, str)
            or not k.strip()
            or (v is not None and (not isinstance(v, str) or not v.strip()))
            for k, v in row.items()
        ):
            raise ValueError("引脚或网名无效")


TOOLS = {
    "workbench": (
        "只读数据工具。可附 baseline 旧版输入对象对照输出，view 选 full、summary、attention 或 changes 逐行对照（需 baseline）。G01–G03 为原三组整组调用。G04–G26 和 T10–T20 的输入按编号放在 data 对象中。可传 G05.low 等子项。revision 标识版本，tools 指定编号。data.supply 为 boards（各含 copies 和 m23 或 csv）、stock、kits、packs，对应 T01 合料/T02 齐套/T03 补料。data.trace 含 pins 和所选工具的 query 或 ends、links 或 required、accessible，对应 T04 查线/T05 跨接/T06 测点。data.lab 含 m25 和 T08 用的 thresholds，对应 T07 统计/T08 漂移/T09 复测。只传对应组的脱敏数据，禁止补造。G19 至 G26 依次为电平、走线压降、储能、按键、总线、Flash、干涉、测试覆盖。T17 至 T20 为阻值匹配、漂移、分流测流、差分时差。字段与边界见 docs/工作台扩展.md。旧版数据可直接使用。omitted 表示本次没有运行。",
        {"revision":"string","tools":"array","data":"object"},
    ),
    "engineering": (
        "按需复核 M19 至 M28、S15 至 S28。revision 为版本字符串，checks 为编号到参数的对象，可选 baseline 对象包含上版 revision 和 checks，可选 limits 按编号及指标传 min 或 max，禁止补造实参。",
        {"revision": "string", "checks": "object"},
    ),
    "bom": ("检查 BOM 数量和位号，csv 为有表头的文本", {"csv": "string"}),
    "pins": (
        "比较逐脚网表，输入均为位号到引脚号到网名的映射",
        {"schematic": "object", "pcb": "object"},
    ),
    "impedance": (
        "单端解析估算。model 为 microstrip 或 stripline，微带 height 指单侧介质厚 H，居中带状线 height 指两参考面总间距 b，与线宽及铜厚同单位，mask 为阻焊修正 Ω",
        {
            "model": "string",
            "dk": "number",
            "width": "number",
            "copper": "number",
            "height": "number",
            "mask": "number",
        },
    ),
    "wiring": (
        "用户已选画法后生成逐脚计划，parts 为含 ref、nets 和可选 page 的对象数组。rules 无覆盖填空对象",
        {"parts": "array", "choice": "string", "rules": "object"},
    ),
    "styles": ("获取原理图画法问题和风险提示", {}),
}


def run_tool(name, args):
    if name not in TOOLS:
        raise ValueError("没有开放此操作")
    if name == "workbench":
        from workbench import model_request
        return model_request(args)
    fields = TOOLS[name][1]
    if name=="engineering" and isinstance(args,dict) and "limits" in args:
        fields={**fields,"limits":"object"}
    if name=="engineering" and isinstance(args,dict) and "baseline" in args:
        fields={**fields,"baseline":"object"}
    obj(args, fields)
    for k, kind in fields.items():
        if (
            type(args[k])
            not in {
                "string": (str,),
                "object": (dict,),
                "array": (list,),
                "number": (int, float),
            }[kind]
        ):
            raise ValueError("参数类型不匹配")
    if name == "styles":
        return schematic_style.question()
    if name == "engineering":
        from engineering import review
        return review(args)
    if name == "bom":
        parts = parts_table.read_bom(args["csv"].encode())
        if not parts:
            raise ValueError("空 BOM")
        return {"count": len(parts), "refs": sorted(p["ref"] for p in parts.values())}
    if name == "pins":
        pinmap(args["schematic"])
        pinmap(args["pcb"])
        return parts_table.compare_pins(**args)
    if name == "impedance":
        return {
            "ohm": round(estimate(**args), 3),
            "evidence": "M05 解析估算，非板厂确认",
        }
    parts = args["parts"]
    for item in parts:
        if (
            not isinstance(item, dict)
            or set(item) - {"ref", "page", "nets"}
            or not isinstance(item.get("ref"), str)
            or type(item.get("page", 0)) not in (int, str)
        ):
            raise ValueError("器件格式不符")
        pinmap({item["ref"]: item.get("nets")})
    return schematic_style.plan(
        {"parts": parts}, args["choice"], args["rules"], announce=False
    )


def task_module(code):
    body=module_text(code)
    if interactions.mode.active():
        body+="\n本地已开启全自动模式。普通决策由 AI 按证据选取，说明风险和依据。缺少画法时用随便，保留用户明确指定的选择。收到退出指令立即停止代选。"
    return body


def prompt(module, task):
    if not isinstance(task, str) or not task.strip() or len(task) > 12000:
        raise ValueError("请提供不超过 12000 个字符的已脱敏问题")
    return (
        task_module(module)
        + """
只返回一个 JSON 对象，字段 summary 为中文答复，questions 为待问问题的字符串数组，tool 为工具名或 none，arguments 为工具参数对象（不用工具填空对象）。
最多选一个工具。只用任务中明确给定的数据，不要补造参数或用户选择。逐题模式没有指定画法时使用 styles。工具列表如下。
"""
        + json.dumps(TOOLS, ensure_ascii=False)
        + "\n用户问题\n"
        + task
    )


def decode(text):
    text = text.lstrip("\ufeff")
    wrapped = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.DOTALL | re.IGNORECASE)
    return controller.loads(wrapped.group(1) if wrapped else text)


def answer(text):
    reply = decode(text)
    obj(reply, ("summary", "questions", "tool", "arguments"))
    if (
        not isinstance(reply["summary"], str)
        or not reply["summary"].strip()
        or not isinstance(reply["questions"], list)
    ):
        raise ValueError("缺少方案说明或问题清单")
    questions = []
    for q in reply["questions"]:
        if not isinstance(q, str) or not q.strip():
            raise ValueError("问题必须是文字")
        questions.append({"question": q, "options": interactions.options(["自行说明"]), "task_option": interactions.mode.DANGER})
    name = reply["tool"]
    args = reply["arguments"]
    if name == "none":
        obj(args, ())
        result = None
    else:
        result = run_tool(name, args)
    return {
        "source": "模型建议，未写工程",
        "summary": reply["summary"],
        "questions": questions,
        "tool": name,
        "model_supplied_arguments": args,
        "local_result": result,
    }
