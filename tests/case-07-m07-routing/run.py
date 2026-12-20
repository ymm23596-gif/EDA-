"""M07 独立回放。所有数值与接口响应都是合成输入。"""

import json
import math
import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from m07 import assess, digest, read_json
from m07_eda import snapshot, verify_native
from m07_geometry import MIL, segment
from m07_rules import min_width


def reject(fn, reason):
    try:
        fn()
    except ValueError as exc:
        assert reason in str(exc), str(exc)
        return
    raise AssertionError(reason)


def sign(u, r):
    for key in ("visual", "review"):
        r[key]["fingerprint"] = digest(u, r)
    return assess(u, r)


def cli_test(u, r):
    source = u["handoff"]["M07"]
    raw = {"uuid": r["pcb_uuid"], "netlist": "mock", "lines": [], "arcs": [], "vias": []}
    cfg = {
        "ref": "模拟坐标系",
        "mm_per_unit": 0.1,
        "origin": [0, 0],
        "layer_ids": [1, 15, 16, 2],
        "y_sign": -1,
        "angle_sign": -1,
    }
    rec = deepcopy(r)
    rec["registration"] = cfg
    for n, route in rec["routes"].items():
        for t in route["tracks"]:
            x, y = t["a"]
            a, b = t["b"]
            raw["lines"].append(
                [n, cfg["layer_ids"][t["layer"] - 1], 10 * x, -10 * y, 10 * a, -10 * b, 10 * t["width"]]
            )
        for v in route["vias"]:
            x, y = v["xy"]
            v["native_type"] = 0
            raw["vias"].append([n, 10 * x, -10 * y, 10 * v["pad_mm"], 10 * v["drill_mm"], 0])
    with (
        patch("m07_eda.positions", return_value=None),
        patch("m07_eda.query", side_effect=[{"params": [], "returns": "array"}] * 3 + [raw]),
    ):
        snap = snapshot("mock", "demo", source)
    rec["readback_sha256"] = snap["sha256"]
    verify_native(snap, source, rec)
    rec["routes"]["VDD"]["tracks"][0]["width"] = 0.75
    reject(lambda: verify_native(snap, source, rec), "原生走线")
    with patch("m07_eda.positions", return_value={"U1": [1, 2, 3, 4]}):
        reject(lambda: snapshot("mock", "demo", source), "移动")
    return "模拟快照、坐标换算、元件移动和原生线宽变化均已检验"


def main():
    u, r = read_json(CASE / "m06.json"), read_json(CASE / "routing.json")
    result = assess(u, r)
    assert result["review_ready"], result["issues"]
    assert result["handoff"]["M08"]["rebuild_copper"] and result["metrics"]["coverage_pct"] == 100
    assert result["metrics"]["via_count"] == 3 and result["metrics"]["pair_skew_mil"] == {"D_N/D_P": 0}
    assert math.isclose(result["length_mm"]["IO"], 50 + 10 * math.sqrt(2), abs_tol=1e-6)
    assert len(result["manual_checks"]) == 2
    assert math.isclose(min_width(0.51, False), 11 * MIL * 1.3)
    assert math.isclose(min_width(2, True), 136 * MIL * 1.3) and min_width(3.1, False) is None
    blocked = {}

    def check(label, key, value, reason):
        ctx = deepcopy({"u": u, "r": r})
        obj = ctx
        keys = key.split(".")
        for k in keys[:-1]:
            obj = obj[int(k) if k.isdigit() else k]
        obj[keys[-1]] = value
        test = sign(ctx["u"], ctx["r"])
        hits = [x for x in test["issues"] if reason in x]
        assert hits and not test["review_ready"] and not test["handoff"], (label, test["issues"])
        blocked[label] = hits[0]
        return test

    io = "r.routes.IO."
    clk = "r.routes.CLK12M."
    dp = "r.routes.D_P."
    vdd = "r.routes.VDD."

    def line(a, b, w=0.25, **kw):
        return dict(a=a, b=b, width=w, layer=1, **kw)

    check("优先级", "r.order", list(reversed(r["order"])), "优先级")
    missing = check("断网", io + "tracks", [], "网表未布通")
    assert missing["metrics"]["coverage_pct"] == 83.333333
    check("换层无孔", clk + "vias", [], "未布通")
    check("缺焊盘", dp + "pads", [], "缺焊盘")
    check("偏离布局", dp + "pads.0.xy", [11, 10], "偏离 M06")
    check("盘宽不足", dp + "pads.0.width", 0.1, "出线宽")
    tracks = r["routes"]["IO"]["tracks"]
    check("桩线", io + "tracks", tracks + [line([20, 40], [20, 38])], "STUB")
    check("自环", io + "tracks", tracks + [line([20, 40], [10, 40])], "自环")
    check("悬空走线", io + "tracks", tracks + [line([60, 48], [65, 48])], "悬空走线")
    check("线宽突变", io + "tracks.1.width", 0.3, "线宽突变")
    check("直角", io + "tracks", [line([10, 40], [20, 40]), line([20, 40], [20, 45])], "直角")
    check("任意角", io + "tracks.2.a", [24, 42], "45 度")
    check("小半径", io + "tracks", [line([10, 40], [11, 40], angle=180)], "弧半径")
    check("板边", io + "tracks.0.a", [1, 40], "板边")
    check("高速板边", dp + "tracks.0.a", [4, 10], "板边")
    check("禁布区", "u.handoff.M07.keepouts.areas.0.polygon", [50, 39, 70, 41], "禁布区")
    check("孔边", "u.handoff.M07.keepouts.holes.0.center", [45, 30], "孔边")
    check("短路", io + "tracks", [line([30, 15], [30, 35])], "异网短接")
    check("3W", io + "tracks", [line([20, 31], [30, 31])], "3W")
    check("孔径", clk + "vias.0.drill_mm", 0.4, "环宽")
    check("过孔未登记", clk + "vias.0.pad_mm", 0.8, "未登记")
    check("悬空孔", clk + "vias.0.xy", [40, 23], "悬空过孔")
    check("孔间距", clk + "vias.0.xy", [40, 20.5], "中心距")
    check("换层超次", clk + "vias", r["routes"]["CLK12M"]["vias"] * 3, "高速换层")
    check("缺回流孔", "r.routes.GND.vias", [], "近邻回流孔")
    check("残桩", clk + "vias.0.stub_mil", 10, "高速过孔残桩")
    check("高速消桩", "u.handoff.M07.timing.rate_gbps", 5, "背钻")
    check("载流不足", vdd + "tracks.0.width", 0.35, "载流线宽")
    check("压降", vdd + "load.drop_pct", 6, "压降超限")
    check("过孔均流", "r.routes.GND.load.amps", 1.7, "电源过孔不足")
    check("跨分割", clk + "split", True, "跨分割")
    check("参考层", "u.handoff.M07.stack.layers.1.continuous", False, "连续地参考层")
    check("包地间距", clk + "guard.pitch_mm", 14, "包地")
    check("差分偏差", dp + "tracks.0.b", [69, 10], "5mil")
    check("差分间距", dp + "tracks", [line([10, 9.9], [70, 9.9])], "等距超限")
    check("差分方向", dp + "tracks", [line([70, 10], [10, 10])], "方向")
    check("耦合不足", dp + "tracks.0.layer", 4, "耦合不足")
    check("差分跨分割", dp + "split", True, "跨分割")
    check("阻抗", dp + "ohm", 105, "阻抗超限")
    check("蛇形", dp + "meander", {}, "蛇形")
    check("金手指", io + "finger", {"window": "partial"}, "金手指")
    check("视觉复核", "r.visual.checks.丝印排列", False, "丝印排列")
    check("预览盲区", "r.visual", {"available": False}, "不可用原因")
    check("自动布线人工复核", "r.review.checks", {}, "自动布线")
    check("M08交接", "r.pours", ["unknown"], "M08")
    check("换层阻抗", clk + "layer_impedance_ref", "", "新层阻抗")
    check("晶振约束", "u.handoff.M07.parts.U1.role", "crystal", "晶振线宽")
    check("自动标记", dp + "automatic", None, "注明是否自动")
    check("颈线例外", io + "tracks.0.neck", {"ref": "U1", "ref_doc": "模拟"}, "颈线")
    check("缺首版说明", "r.baseline", {}, "首版")
    check("相邻层非正交", io + "tracks", [dict(line([10, 10], [70, 10]), layer=2)], "相邻层")
    check("10W", "u.handoff.M07.networks.CLK12M.parallel_w", 10, "10W")
    check(
        "焊盘意外接触",
        io + "tracks",
        [line([10, 40], [10.25, 40]), line([10.25, 40], [70, 40])],
        "同层意外",
    )
    check("高速不相切", dp + "tracks", [line([10, 10], [30, 10]), line([30, 10], [40, 20])], "不相切")
    check("地孔波长边界", clk + "guard.wavelength_mm", 200, "包地")
    check(
        "蛇形振幅",
        dp + "meander",
        {"timing_ref": "模拟时序", "amplitude_mm": 0.74, "pitch_mm": 1, "within_pair_first": True},
        "蛇形",
    )
    exact = deepcopy(r)
    fixture = deepcopy(u)
    end = [70 - 5 * MIL, 10]
    exact["routes"]["D_P"]["pads"][1]["xy"] = end
    exact["routes"]["D_P"]["tracks"][0]["b"] = end
    fixture["handoff"]["M07"]["parts"]["U2"]["pads"]["2"] = end
    exact["baseline"]["pair_skew_mil"]["D_N/D_P"] = 5
    assert sign(fixture, exact)["review_ready"]
    arc = deepcopy(r)
    arc["routes"]["IO"]["tracks"] = [
        line([10, 40], [20, 40]),
        line([20, 40], [25, 45], angle=90),
        line([25, 45], [30, 50], angle=-90),
        line([30, 50], [50, 50]),
        line([50, 50], [55, 45], angle=-90),
        line([55, 45], [60, 40], angle=90),
        line([60, 40], [70, 40]),
    ]
    assert sign(u, arc)["review_ready"]
    fanout, bga = deepcopy(r), deepcopy(u)
    bga["handoff"]["M07"]["parts"]["U1"]["bga"] = True
    bga["handoff"]["M07"]["rules"]["trace_mm"] = 6 * MIL
    neck = {"ref": "U1", "taper_deg": 20, "ref_doc": "模拟扇出", "pad_via_gap_mm": 0.3}
    fanout["routes"]["IO"]["tracks"] = [
        line([10, 40], [10.5, 40], 6 * MIL, neck=neck),
        line([10.5, 40], [70, 40]),
    ]
    assert sign(bga, fanout)["review_ready"]
    neck["taper_deg"] = 31
    assert not sign(bga, fanout)["review_ready"]
    worse = check("基线退步", "r.baseline.via_count", 2, "劣于")
    assert len(worse["choices"]) == 4
    assert any("随便" in opt and "最终成品可能不理想" in opt for opt in worse["choices"])
    d = deepcopy(r)
    d["baseline"]["via_count"] = 2
    d["decision"] = {
        "choice": "B",
        "user_ref": "模拟确认",
        "reason": "演示增加回流孔",
        "fingerprint": digest(u, d),
    }
    approved = sign(u, d)
    assert approved["review_ready"] and approved["risks"]
    d["routes"]["IO"]["tracks"] = []
    d["decision"]["fingerprint"] = digest(u, d)
    assert sign(u, d)["handoff"] is None
    blind = assess(u, dict(r, visual={"available": False, "reason": "模拟无预览"}))
    assert blind["review_ready"] and blind["risks"]
    assert not assess(u, dict(r, revision="NEW"))["review_ready"]
    reject(lambda: assess(dict(u, review_ready=False), r), "M06")
    reject(lambda: assess(u, dict(r, routes={})), "网络清单")
    reject(lambda: assess(u, dict(r, data_kind="project")), "类别")
    reject(lambda: assess(u, dict(r, layout_digest="OLD")), "指纹")
    _, length, rad, _ = segment(line([0, 0], [1, 1], angle=90))
    assert math.isclose(rad, 1) and math.isclose(length, math.pi / 2)
    return {
        "fixture": result,
        "blocked": blocked,
        "regression_choices": worse["choices"],
        "accepted_risk": approved["risks"],
        "preview_unavailable": blind["risks"],
        "cli": cli_test(u, r),
    }


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2, allow_nan=False))
