"""在合成交接上检查 M05，所有变更都在内存中进行。"""

from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from m02 import proposal_id, read_json, timestamp
from m04 import evaluate, fingerprint
from m05 import assess, estimate
from m05_eda import readback


def require(condition, label):
    if not condition:
        raise AssertionError(label)


def upstream():
    """从案例 04 的双页数据重新生成四层、带时钟的 M04 交接。"""
    source = CASE.parent / "case-04-m04-schematic"
    plan, manual, drawing = [read_json(source / name) for name in
                             ("plan.json", "evidence.json", "drawing.json")]
    context = plan["example_context"]
    plan["process"]["layers"] = 4
    plan["process"]["limits"]["layers"] = [4, 4]
    plan["confirmed_id"] = proposal_id(context, plan)
    manual["proposal_id"] = drawing["proposal_id"] = plan["confirmed_id"]
    drawing = json.loads(json.dumps(drawing).replace('"VOUT"', '"CLK12M"'))
    drawing["nets"]["CLK12M"] = {"kind": "clock", "critical": True,
                                  "req": ["DEMO-01"], "controlled": True}
    drawing["fixture_erc"]["fingerprint"] = fingerprint(drawing)
    return evaluate(context, plan, manual, drawing, timestamp(plan["example_time"]))


def run():
    schematic = upstream()
    require(schematic == read_json(CASE / "m04.json"), "M04 交接变化")
    pcb = read_json(CASE / "pcb.json")
    original = assess(schematic, pcb)
    require(original["review_ready"], original["issues"])
    require(original["impedance"]["CLK12M"]["ohm"] == 49.0078, "微带解析估算")
    stripline = estimate("stripline", 4.2, 0.16, 0.035, 0.45, 0)
    require(round(stripline, 4) == 48.5278, "带状线解析估算")
    require(original["handoff"]["M06"]["placement_rules"] == schematic["handoff"]["placement_rules"],
            "丢失 M03 摆位约束")
    failures = {}

    def reject(label, report, reason):
        require(not report["review_ready"] and report["handoff"] is None, label)
        require(any(reason in issue for issue in report["issues"]), (label, report["issues"]))
        failures[label] = report["issues"]

    cases = [
        ("ERC 非零", "sch.erc.errors", 1, "ERC"),
        ("M15 缺失", "sch.handoff.next_module", "M15", "M15"),
        ("空白 PCB", "pcb.sync.method", "blank", "导入"),
        ("错板", "pcb.sync.board", "OTHER", "导入"),
        ("旧版网表", "pcb.sync.fingerprint", "old", "需更新"),
        ("改版未更新", "pcb.sync.previous_fingerprint", "old", "改版"),
        ("引脚错接", "pcb.sync.pin_nets.U1.1", "GND", "U1.1"),
        ("NC 误接", "pcb.sync.pin_nets.U2.2", "GND", "U2.2"),
        ("封装失配", "pcb.sync.packages.R1", "OTHER", "封装"),
        ("铜厚不对称", "pcb.stack.layers.0.copper_mm", 0.05, "不对称"),
        ("介质不对称", "pcb.stack.gaps_mm.0", 0.24, "不对称"),
        ("参考层过远", "pcb.stack.gaps_mm", [0.21, 1.04, 0.21], "参考距离"),
        ("参考面分割", "pcb.stack.layers.1.continuous", False, "完整参考面"),
        ("缺批次 Dk", "pcb.stack.dk_batch_ref", "", "Dk"),
        ("板厂未确认", "pcb.factory.confirmation_ref", "", "板厂能力"),
        ("特种工艺未确认", "sch.handoff.process.special", ["HDI"], "单独确认"),
        ("板框未锁", "pcb.outline.locked", False, "板框"),
        ("缺禁布区", "pcb.outline.keepouts", "", "结构预留"),
        ("缺实时证据", "pcb.rules.realtime_ref", "", "实时 DRC"),
        ("实时 DRC 关闭", "pcb.rules.realtime_drc", False, "实时 DRC"),
        ("短路检查关闭", "pcb.rules.short_check", False, "短路检查"),
        ("线宽越界", "pcb.rules.trace_mm", 0.1, "量产下限"),
        ("线距越界", "pcb.rules.space_mm", 0.1, "量产下限"),
        ("漏网络", "pcb.rules.classes.signal", [], "网络类"),
        ("缺差分规则", "sch.handoff.networks.CLK12M.pair", "CLK_N", "差分规则"),
        ("缺等长规则", "sch.handoff.networks.CLK12M.length_group", "BUS", "等长组"),
        ("缺安规规则", "sch.handoff.networks.VIN.high_voltage", True, "K18"),
        ("缺阻抗规则", "pcb.rules.impedance", {}, "阻抗规则"),
        ("阻抗超差", "pcb.rules.impedance.CLK12M.width_mm", 0.4, "超出指定公差"),
        ("阻焊未核实", "pcb.rules.impedance.CLK12M.mask_ref", "", "阻焊"),
        ("宽度变化", "pcb.rules.impedance.CLK12M.constant_width", False, "中途变化"),
        ("环宽不足", "pcb.vias.0.pad_mm", 0.5, "环宽"),
        ("孔径过小", "pcb.vias.0.drill_mm", 0.25, "板厂下限"),
        ("厚径比超限", "pcb.factory.max_aspect.PTH", 5, "厚径比"),
        ("盘中孔未处理", "pcb.vias.0.in_pad", True, "平整化"),
        ("过孔过多", "pcb.vias", pcb["vias"] * 4, "过孔规格"),
        ("高速背钻未评估", "pcb.timing.rate_gbps", 5, "背钻评估"),
    ]
    for label, path, value, expected in cases:
        data = {"sch": deepcopy(schematic), "pcb": deepcopy(pcb)}
        target = data
        *parts, key = path.split(".")
        for step in parts:
            target = target[int(step)] if isinstance(target, list) else target[step]
        target[int(key) if isinstance(target, list) else key] = value
        reject(label, assess(data["sch"], data["pcb"]), expected)

    deep = deepcopy(schematic)
    deep["handoff"]["next_module"] = "M15"
    confirmation = {"review_ready": True, "fingerprint": schematic["fingerprint"],
                    "data_kind": "fixture", "rigor_level": deep["handoff"]["rigor_level"],
                    "margins": {"5V": {"isat_ratio": 1.5}}, "handoff": {"M06": []}}
    require(assess(deep, pcb, confirmation)["review_ready"], "同版 M15")
    reject("过期 M15", assess(deep, pcb, dict(confirmation, fingerprint="old")), "M15")
    l1 = deepcopy(schematic)
    l1["handoff"]["rigor_level"] = "L1"
    l1["handoff"]["process"]["special"] = ["HDI"]
    reject("L1 启用 HDI", assess(l1, pcb), "L1")
    low = read_json(CASE.parent / "case-04-m04-schematic/实际输出/结果.json")["fixture"]
    low_pcb = deepcopy(pcb)
    low_pcb["sync"].update(fingerprint=low["fingerprint"], proposal_id=low["handoff"]["proposal_id"],
                           pin_nets=low["handoff"]["pin_nets"])
    low_pcb["timing"].update(max_mhz=4, rise_ns=5)
    low_pcb["stack"].update(layers=low_pcb["stack"]["layers"][:2], gaps_mm=[1.53])
    low_pcb["stack"]["layers"][0]["high_speed"] = False
    low_pcb["rules"].update(impedance={}, classes={"power":["VIN","GND","VOUT"], "signal":[]})
    require(assess(low, low_pcb)["review_ready"], "低速二层")
    low_pcb["timing"]["max_mhz"] = 5
    reject("5 MHz 边界", assess(low, low_pcb), "多层板")
    low_pcb["timing"].update(max_mhz=4, rise_ns=4.99)
    reject("快速边沿", assess(low, low_pcb), "多层板")
    coupled = deepcopy(schematic)
    pair_pcb = deepcopy(pcb)
    for record in (coupled["handoff"], pair_pcb["sync"]):
        record["pin_nets"]["U1"].update({"3": "D_P", "4": "D_N"})
        record["pin_nets"]["U2"].update({"3": "D_P", "4": "D_N"})
    pair_pcb["rules"]["differential"] = {}
    for name, other in (("D_P", "D_N"), ("D_N", "D_P")):
        coupled["handoff"]["networks"][name] = {"kind": "differential", "pair": other}
        pair_pcb["rules"]["classes"]["signal"].append(name)
        pair_pcb["rules"]["differential"][name] = "模拟差分规则"
        pair_pcb["rules"]["impedance"][name] = {
            "layer": 1, "model": "differential", "spacing_mm": 0.25, "width_mm": 0.27,
            "target_ohm": 90, "calculated_ohm": 91, "calculator_ref": "示例耦合计算记录",
            "constant_width": True, "tolerance_pct": 6,
        }
    paired = assess(coupled, pair_pcb)
    require(paired["review_ready"], paired["issues"])
    del pair_pcb["rules"]["impedance"]["D_P"]["calculator_ref"]
    reject("差分缺计算记录", assess(coupled, pair_pcb), "含耦合")
    replies = [{"connected": True, "versionMatch": True, "resultChannel": True},
               [{"sessionId": "test", "origin": "cli", "status": "alive"}],
               *[{"params": [], "returns": {"type": "object"}} for _ in range(5)],
               {"uuid": "demo", "stack": {"n": 4}, "rules": {"unit": "mm"},
                "netRules": [], "netlist": "test"}]
    with patch("m05_eda.query", side_effect=replies):
        require(len(readback("mock", "test", "demo")["sha256"]) == 64, "模拟回读")
    with patch("m05_eda.query", side_effect=replies):
        try:
            readback("mock", "test", "other")
        except ValueError as exc:
            require("身份" in str(exc), str(exc))
        else:
            raise AssertionError("错板未拦截")
    return {"fixture": original, "stripline_example_ohm": round(stripline, 4),
            "blocked": failures, "simulated_readback": "通过", "low_speed": "通过"}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
