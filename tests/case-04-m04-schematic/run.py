"""双页合成案例。仅在内存中改变输入，不调用工程会话。"""

from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from m02 import read_json, timestamp
from m04 import evaluate, fingerprint, VISUAL_ITEMS
from m04_eda import native_check


def require(condition, label):
    if not condition:
        raise AssertionError(label)


def run():
    plan = read_json(CASE / "plan.json")
    manual = read_json(CASE / "evidence.json")
    drawing = read_json(CASE / "drawing.json")
    context = plan["example_context"]
    now = timestamp(plan["example_time"])

    def check(data):
        return evaluate(context, plan, manual, data, now)

    original = check(drawing)
    require(original["review_ready"] and original["visual"] == "geometry_only", original)
    require(original["nc_pins"] == ["U2.2"], "NC 清点")
    require(original["req_coverage"]["DEMO-01"] == ["U2", "VOUT"], "追溯")
    require(original["handoff"]["placement_rules"][0]["mandatory"], "M03 约束")
    failures = {}

    def reject(label, report, reason):
        require(not report["review_ready"] and report["handoff"] is None, label)
        require(any(reason in issue for issue in report["issues"]), (label, report["issues"]))
        failures[label] = report["issues"]

    broken = deepcopy(manual)
    broken["records"]["DEMO-ITEM"]["read_complete"] = False
    reject("前置研读", evaluate(context, plan, broken, drawing, now), "M03")
    cases = [
        ("纸张", "pages.0.paper", "A3", "规格"),
        ("重大修改缺记录", "major_change", True, "重大修改"),
        ("模块压字", "pages.0.labels.1.box", [150, 16, 165, 50], "模块框压标签"),
        ("未命名网络", "nets.Net1", {"kind": "signal"}, "语义"),
        ("多板", "pages.1.board", "OTHER", "同一目标板"),
        ("标题栏", "pages.0.title.company", "", "标题栏"),
        ("框线", "pages.0.modules.演示供电.style", "solid", "虚线框"),
        ("器件越界", "pages.0.components.0.box", [-1, 12, 10, 30], "超图框"),
        ("导线越界", "pages.0.wires.0.points.1", [-1, 55], "连线"),
        ("引脚压框", "pages.0.components.0.pins.1.point", [18, 50], "压框"),
        ("空接标签", "pages.0.labels.1.anchor", [199, 59], "锚点"),
        ("虚连", "pages.1.components.0.pins.1.point", [125, 56], "缺少导线"),
        ("跨页标签", "pages.1.labels", [], "跨页"),
        ("重复位号", "pages.1.components.0.ref", "U1", "重复"),
        ("封装", "pages.1.components.0.package", "OTHER", "封装"),
        ("属性", "pages.1.components.1.power", "", "属性"),
        ("缺引脚", "pages.1.components.0.pins", {}, "引脚清单"),
        ("关键器件", "pages.1.components.0.req", [], "REQ"),
        ("裸露引脚", "pages.1.components.0.pins.2.nc", False, "悬空"),
        ("NC 接网", "pages.1.components.0.pins.2.net", "GND", "同时标 NC"),
        ("定电平", "pages.1.components.0.pins.2.requires_bias", True, "定电平"),
        ("高速去耦", "pages.0.components.0.high_speed", True, "去耦"),
        ("去耦分组", "pages.0.components.1.group_ref", "OTHER", "去耦器件"),
        ("低有效", "nets.VOUT.active_low", True, "低有效"),
        ("差分", "nets.VOUT.pair", "MISSING", "差分"),
        ("时钟", "nets.VOUT.kind", "clock", "频率"),
        ("电流标注", "nets.VIN.high_current", True, "电流"),
        ("I2C", "nets.VOUT.kind", "i2c", "上下拉"),
        ("接口", "nets.VOUT.kind", "interface", "防护"),
        ("ADC", "nets.VOUT.kind", "adc_supply", "隔离"),
        ("autoNC 未确认", "authoring", "M14", "autoNC"),
        ("ERC 错误", "fixture_erc.violations", [{"type": "error"}], "ERC 存在"),
        ("致命错误", "fixture_erc.violations", [{"type": "fatalError"}], "ERC 存在"),
        ("未知级别", "fixture_erc.violations", ["?"], "判定"),
        ("视觉待验收", "visual.available", True, "视觉证据"),
        ("未探测", "visual", {}, "尚未探测"),
    ]
    for label, path, value, reason in cases:
        data = deepcopy(drawing)
        target = data
        *steps, key = path.split(".")
        for step in steps:
            target = target[int(step)] if isinstance(target, list) else target[step]
        target[int(key) if isinstance(target, list) else key] = value
        data["fixture_erc"]["fingerprint"] = fingerprint(data)
        reject(label, check(data), reason)
    stale = deepcopy(drawing)
    stale["pages"][0]["title"]["reviewer"] = "新审阅人"
    reject("旧检查记录", check(stale), "版本")
    untraced = deepcopy(drawing)
    untraced["pages"][1]["components"][0]["req"] = []
    untraced["nets"]["VOUT"]["req"] = []
    untraced["fixture_erc"]["fingerprint"] = fingerprint(untraced)
    reject("需求遗漏", check(untraced), "无原理图追溯对象")
    data = deepcopy(drawing)
    data["authoring"] = "M14"
    data["deep_power"] = True
    digest = fingerprint(data)
    data["fixture_erc"] = {"fingerprint": digest, "violations": [{"type": "warn"}]}
    data["auto_nc"] = {"confirmed": True, "pins": ["U2.2"], "fingerprint": digest}
    pages = {}
    for page in data["pages"]:
        pages[page["uuid"]] = {"image": "模拟预览.png", "review_ref": "模拟验收记录",
                               **dict.fromkeys(VISUAL_ITEMS, True)}
    data["visual"] = {"available": True, "approved": True, "fingerprint": digest, "pages": pages}
    verified = check(data)
    require(verified["review_ready"] and verified["handoff"]["next_module"] == "M15", verified)
    require(verified["erc"]["warnings"] == 1 and verified["erc"]["errors"] == 0, "警告分级")
    pages["sample-page-1"]["框线压字"] = False
    reject("单页验收失败", check(data), "视觉验收")

    # 验证会话、图页身份和返回值处理。此分支使用模拟的 CLI 响应。
    native_pages = [[drawing["uuid"], p["uuid"], p["name"]] for p in drawing["pages"]]
    responses = [
        {"connected": True, "versionMatch": True, "resultChannel": True}, [{"sessionId": "test", "origin": "cli", "status": "alive"}],
        {"example": "waitForAllDocsConsistent"}, {"example": "getCurrentSchematicAllSchematicPagesInfo"},
        {"example": "check(true, false, true)"}, {"pages": native_pages, "violations": []},
    ]
    with patch("m04_eda.query", side_effect=responses):
        require(native_check("fixture", "test", drawing) == [], "原生响应解析")
    with patch("m04_eda.query", side_effect=responses):
        try:
            native_check("fixture", "test", dict(drawing, uuid="OTHER"))
        except ValueError as error:
            require("图页集合" in str(error), str(error))
        else:
            raise AssertionError("接受了其他原理图的检查结果")
    return {"fixture": original, "blocked": failures, "simulated_cli_scope": "通过",
            "warning_and_M15": "通过", "simulated_auto_nc_and_visual": "通过"}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
