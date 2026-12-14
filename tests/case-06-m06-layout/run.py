"""M06 合成数据回归。DXF 临时文件仅写在本案例目录。"""

from copy import deepcopy
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
os.environ["XDG_CACHE_HOME"] = str(ROOT / ".local/cache")
sys.path.insert(0, str(ROOT / "src"))

from m06 import assess, fingerprint, load_dxf, polygon, positions, read_json


def reject(call, text):
    try:
        call()
    except ValueError as exc:
        assert text in str(exc), str(exc)
        return str(exc)
    raise AssertionError(text)


def evaluate(u, l):
    l = deepcopy(l)
    digest = fingerprint(l, u, polygon(l["outline"]))
    for key in ("visual", "review", "assembly"):
        if key in l:
            l[key]["fingerprint"] = digest
    return assess(u, l)


def check_dxf(layout, upstream, good):
    import ezdxf
    with TemporaryDirectory(dir=CASE) as temp:
        path = Path(temp) / "outline.dxf"
        doc = ezdxf.new(units=ezdxf.units.MM)
        ring = doc.modelspace().add_lwpolyline(layout["outline"], close=True,
                                              dxfattribs={"layer": "OUTLINE"})
        doc.saveas(path)
        board = load_dxf(path, "OUTLINE")
        assert board.area == 5850
        assert assess(upstream, layout, board)["layout_digest"] == good["layout_digest"]
        ring.closed = False
        doc.saveas(path)
        reject(lambda: load_dxf(path, "OUTLINE"), "闭合")
        doc.units = 0
        doc.saveas(path)
        reject(lambda: load_dxf(path, "OUTLINE"), "单位")
    return {"area_mm2": board.area, "open_rejected": True, "unitless_rejected": True}


def check_readback():
    def read(rows):
        docs = [{"params": [], "returns": "fixture"}] * 7
        with patch("m06_eda.check_session") as gate, patch(
                "m06_eda.query", side_effect=docs + [{"uuid": "mock", "placements": rows}]):
            result = positions("mock", "demo", "mock")
            gate.assert_called_once_with("mock", "demo", "mock")
            return result
    row = dict(ref="D1", x=1, y=2, layer=1, rotation=90)
    assert read([row]) == {"D1": [1, 2, 1, 90]}
    reject(lambda: read([row, row]), "重复位号")
    reject(lambda: read([dict(row, x=float("inf"))]), "坐标")
    return "模拟响应通过，重复位号与非有限坐标已拒绝"


def main():
    u = read_json(CASE / "m05.json")
    l = read_json(CASE / "layout.json")
    good = assess(u, l)
    assert good["review_ready"] and not good["issues"]
    m7 = good["handoff"]["M07"]
    assert m7["rules"] == u["handoff"]["M07"]["rules"]
    assert m7["guard_nets"] == ["CLK12M"] and m7["keepouts"]["edge_mm"]["high_speed"] == 4.8
    assert m7["keepouts"]["areas"][1]["block"] == ["copper", "tracks"]
    assert len(good["proposal"]["marks"]) == 3 and len(good["proposal"]["rails"]) == 2
    assert good["metrics"]["clear_count"] == 3 and good["metrics"]["thermal_mm"]["min_gap_mm"] == 49
    blocked = {}

    def check(label, path, value, message):
        data = deepcopy(l)
        obj = data
        keys = path.split(".")
        for key in keys[:-1]:
            obj = obj[int(key) if key.isdigit() else key]
        obj[keys[-1]] = value
        result = evaluate(u, data)
        assert not result["review_ready"] and result["handoff"] is None, label
        hits = [r for r in result["issues"] if message in r["finding"]]
        assert hits, (label, result["issues"])
        blocked[label] = hits[0]

    check("缺区", "zones", {}, "缺少分区")
    check("分区重叠", "zones.数字控制", [0,29,50,60], "重叠")
    check("凹口越界", "parts.J2.body", [90,52,94,56], "越出板框")
    check("板边间距", "parts.J1.body", [1,12,7,18], "器件离板边")
    check("分板侧", "vcut", [[[0,0],[0,60]]], "器件离 V-CUT")
    check("安装孔", "holes.0.center", [4,15], "安装孔干涉")
    check("限高区", "parts.U2.height_mm", 10, "限高")
    check("跨面", "parts.U4.side", "bottom", "跨面")
    check("波峰焊", "wave_shadows", [[18,42,20,44]], "阴影")
    check("插件焊盘", "tht_pads", [[18,42,20,44]], "插件")
    check("BGA", "parts.U2.bga", True, "BGA")
    check("返修", "limits.rework_mm", 30, "拆焊")
    check("模拟隔离", "limits.analog_mm", 50, "模拟隔离")
    check("热敏隔离", "limits.thermal_mm", 50, "热敏隔离")
    check("去耦恰好2mm", "parts.C1.pads.1", [19,43], "去耦贴脚")
    check("去耦接错", "parts.C1.target", ["U2","2"], "连接网络")
    check("晶振距离", "limits.crystal_mm", 3, "关键器件近置")
    check("包地缺失", "parts.Y1.guard_nets", [], "晶振")
    check("天线全层", "parts.ANT1.clear_layers", [1,2], "天线")
    check("散热通道", "parts.Q1.cooling_channel_ref", "", "散热通道")
    check("数量级隔离", "ground_barrier_ref", "", "地线隔离")
    check("手册约束", "placement_refs", {}, "M03")
    check("电流路径", "current_path", [], "缺电流")
    check("无共用网络", "signal_path", ["J1","J2"], "非地网络")
    check("输入电容", "limits.switch_cap_mm", 0.5, "输入陶瓷")
    check("功率路径", "buck.max_path_mm", 10, "中心距")
    check("反馈串扰", "buck.feedback", [[36,14],[53,14]], "噪声源")
    check("同步换流", "buck.commutation_ref", "", "换流")
    check("接地频段", "ground.mode", "single", "频段")
    check("数模接地", "ground.analog_join", "", "数模地")
    check("缺关键测试点", "test_points", [], "缺关键测试点")
    check("测试点过小", "test_points.0.diameter_mm", 0.99, "测试点直径")
    check("Mark共线", "marks", [[3,3],[15,3],[97,3]], "标记")
    check("走线禁区", "keepouts", [[17,14,18,16]], "候选通道")
    check("孔边1mm", "holes.0.center", [12,17.5], "候选通道")
    check("高速板边", "probes.CLK12M.points", [[29,43],[30,57],[33,43]], "候选通道")
    check("晶振穿越", "probes.CLK12M.points", [[29,43],[34,46],[34,43],[33,43]], "候选通道")
    check("错误端点", "probes.VIN.points", [[7,15],[29,15]], "端点")
    check("线宽变化", "probes.CLK12M.width_mm", 0.2, "线宽")
    check("关键网遗漏", "priority", ["VIN"], "关键网络")
    check("视觉不合格", "visual.checks.丝印初排", False, "丝印")
    check("三维记录缺失", "assembly", {}, "通过记录")
    check("评审缺失", "review", {}, "通过记录")
    check("预览盲区未说明", "visual", {"available": False}, "不可用原因")

    stale = assess(u, dict(l, revision="DEMO-07"))
    assert not stale["review_ready"] and len(stale["issues"]) == 3
    unknown = assess(u, dict(l, visual={"available": False, "reason": "模拟无预览接口"}))
    assert unknown["review_ready"] and unknown["handoff"]["M07"]["risks"][0]["level"] == "风险"
    for level in ("L1", "L2", "L3"):
        alt = deepcopy(u)
        alt["handoff"]["M06"]["rigor_level"] = level
        assert evaluate(alt, dict(l, review={}))["review_ready"] == (level == "L1")
        assert not evaluate(alt, dict(l, assembly={}))["review_ready"]
    power = deepcopy(u)
    power["handoff"]["M06"]["power_review"] = {"review_ready": True, "fingerprint": u["fingerprint"]}
    assert not evaluate(power, deepcopy(l))["review_ready"]
    assert evaluate(power, dict(deepcopy(l), power_constraints_ref="模拟 M15 检查"))["review_ready"]
    rule = {"ref": "C1", "near": "U2", "max_mm": 0.001}
    power["handoff"]["M06"]["power_review"]["handoff"] = {"M06": [rule]}
    assert not evaluate(power, dict(deepcopy(l), power_constraints_ref="模拟 M15 检查"))["review_ready"]
    rule["max_mm"] = 20
    assert evaluate(power, dict(deepcopy(l), power_constraints_ref="模拟 M15 检查"))["review_ready"]
    reject(lambda: assess(dict(u, review_ready=False), l), "M05")
    reject(lambda: assess(u, dict(l, pcb_uuid="other")), "PCB")
    reject(lambda: assess(u, dict(l, data_kind="project")), "来源")
    reject(lambda: assess(u, dict(l, parts={})), "封装")
    reject(lambda: polygon([[0,0],[8,8],[0,8],[8,0]]), "自交")
    return {"fixture": good, "blocked": blocked, "stale": stale["issues"],
            "blind_spots": unknown["issues"], "dxf": check_dxf(l, u, good), "cli": check_readback()}


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2, allow_nan=False))
