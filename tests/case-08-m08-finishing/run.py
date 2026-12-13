"""M08 复用 M07 保存的合成输出，离线回放收尾与复扫。"""

import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from m08 import assess, fingerprint, read_json
from m08_eda import snapshot, verify


def reject(call, reason):
    try:
        call()
    except ValueError as err:
        assert reason in str(err), err
        return
    raise AssertionError(reason)


def native_test(s, r):
    s = deepcopy(s)
    r = deepcopy(r)
    s["registration"] = {"layer_ids": [1, 15, 16, 2]}
    s["netlist_sha256"] = hashlib.sha256(b"demo").hexdigest()
    raw = {"uuid": s["pcb_uuid"], "pours": [], "copper": [], "strings": [], "violations": []}
    for i, area in enumerate(r["copper"]):
        area.update(native_id=str(i), area_id="sim")
        raw["pours"].append(
            {
                "id": str(i),
                "net": area["net"],
                "layer": s["registration"]["layer_ids"][area["layer"] - 1],
                "preserve": False,
            }
        )
        raw["copper"].append({"parent": str(i), "areas": [{"id": "sim"}]})
    for t in r["silk"]:
        t["native"] = [3 if t["side"] == "top" else 4, t["text"], 1, 2, 3, 4, t["mirror"]]
        raw["strings"].append(t["native"])
    with (
        patch("m08_eda.routing_snapshot", return_value={"sha256": "mock", "data": {"netlist": "demo"}}),
        patch("m08_eda.verify_geometry") as gate,
        patch("m08_eda.query", return_value=raw),
    ):
        snap = snapshot("mock", "session", s)
        gate.assert_called_once()
        s["netlist_sha256"] = "old"
        reject(lambda: snapshot("mock", "session", s), "网表变化")
    r["readback_sha256"] = snap["sha256"]
    issues = []

    def add(reason, obj):
        issues.append(reason)

    verify(s, r, snap, add)
    assert not issues
    raw["violations"].append("mock")
    raw["pours"][0]["preserve"] = True
    raw["copper"].pop()
    verify(s, r, snap, add)
    assert set(issues) == {"原生 DRC 有未决项", "保留孤岛", "实际填充清单不一致"}
    return issues


def main():
    u = read_json(CASE.parent / "case-07-m07-routing/实际输出/结果.json")["fixture"]
    s = u["handoff"]["M08"]
    before = read_json(CASE / "before.json")
    after = read_json(CASE / "finish.json")
    failed = assess(u, before)
    assert failed["handoff"] is None
    assert [x["code"] for x in failed["issues"]] == ["钢网面积比", "锡量越界"]
    assert all(
        x["object"] == "U1.1" and x["xy_mm"] == [10, 20] and x["net"] == "CLK12M"
        for x in failed["issues"]
    )
    assert [c["option"] for c in failed["suggestions"]] == list("ABC")
    assert failed["suggestions"][0]["aperture_mm"] == [0.18, 0.16]
    passed = assess(u, after, before=before)
    assert passed["review_ready"] and passed["comparison"]["resolved"], passed["issues"]
    assert len(passed["handoff"]["M11"]["production"]["impedance"]) == 4
    assert passed["handoff"]["M09"]["rebuild_copper"] is False
    assert not assess(u, after)["review_ready"]
    altered = deepcopy(after)
    altered["change"]["option"] = "B"
    assert not assess(u, altered, before=before)["comparison"]["resolved"]
    changed = deepcopy(before)
    changed["revision"] = "different"
    assert not assess(u, after, before=changed)["review_ready"]
    reject(lambda: assess(dict(u, review_ready=False), after), "M07")
    reject(lambda: assess(u, dict(after, data_kind="project")), "类别")
    reject(lambda: assess(u, dict(after, routing_digest="stale")), "版本")
    control = deepcopy(after)
    del control["change"]
    assert assess(u, control)["review_ready"]
    assert not assess(u, dict(control, revision="NEW"))["review_ready"]
    blocked = {}

    def run(data, up=u):
        data["review"]["digest"] = fingerprint(up["handoff"]["M08"], data)
        return assess(up, data)

    def check(label, path, value, reason):
        r = deepcopy(control)
        obj = r
        keys = path.split("/")
        for k in keys[:-1]:
            obj = obj[int(k) if k.isdigit() else k]
        obj[keys[-1]] = value
        result = run(r)
        hits = [p for p in result["issues"] if reason in p["code"]]
        assert not result["review_ready"] and not result["handoff"] and hits, (label, result["issues"])
        blocked[label] = hits[0]
        return result

    check("先覆铜后泪滴", "events", list(reversed(control["events"])), "顺序")
    check("漏重建", "events", control["events"][:2] + control["events"][3:], "顺序")
    check("旧线泪滴", "events/0/routing_digest", "old", "版本")
    check("缺重建证据", "events/2/ref", "", "顺序")
    check("DRC错误", "drc_errors", 1, "清零")
    check("孤岛", "copper/0/outline", [50, 22, 60, 24], "孤立铜岛")
    check("分裂孤岛", "copper/0/voids", [[45, 20, 46, 24]], "孤立铜岛")
    check("保留孤岛", "copper/1/islands", True, "保留孤岛")
    check("填充工具", "copper/1/tool", "fill", "多边形")
    check("异网线距", "copper/0/outline", [8, 20.4, 72, 23], "异网走线")
    check("异网焊盘", "copper/0/outline", [8, 19, 72, 23], "异网焊盘")
    check("板边间距", "copper/0/outline", [0.2, 21, 72, 23], "板边")
    check("漏铺电源", "copper", control["copper"][:2], "铺铜网络")
    check("散热孔", "copper/0/vent_ref", "", "散热孔")
    check("普通焊盘", "pads/U1.5/connection", "solid", "连接方式")
    check("功率焊盘", "pads/U1.4/high_current", True, "连接方式")
    check("丝印笔画", "silk/0/stroke_mm", 0.15, "丝印字高")
    check("丝印字高", "silk/0/height_mm", 1, "丝印字高")
    check("底层镜像", "silk/4/mirror", False, "方向或越界")
    check("丝印压焊盘", "silk/0/box", [9, 19, 12, 22], "丝印压")
    check("丝印压过孔", "silk/1/box", [39, 19, 41, 21], "丝印压")
    check("位号方向", "silk/1/rotation", 90, "位号")
    check("极性", "polarized", ["U1"], "极性")
    check("丝印待办", "silk_actions", {}, "待办")
    check("过孔盖油", "via_mask", {"GND/V1": "tent", "GND/V2": "open", "CLK12M/V1": "tent"}, "盖油")
    check("阻焊开窗", "pads/U1.1/mask_mm", 0.09, "阻焊开窗")
    check("阻焊桥", "pads/U1.2/mask_mm", 0.16, "阻焊桥")
    check("细间距评估", "pads/U1.2/pitch_mm", 0.4, "细间距")
    check("贴装阴影", "pads/U1.1/shadow", True, "波峰焊阴影")
    check("热焊盘", "pads/U1.1/thermal", True, "热焊盘")
    check(
        "插件外环",
        "pads/U1.1",
        {"mount": "THT", "hole_mm": 0.25, "lead_mm": 0.2, "length_mm": 0.25, "mask_mm": 0.1},
        "插件孔",
    )
    check("立碑", "pads/U1.2/aperture_mm", [0.18, 0.16], "立碑")
    check("钢网桥连", "stencil/min_web_mm", 0.4, "钢网桥连")
    check("丝印重叠", "silk/1/box", control["silk"][0]["box"], "丝印重叠")
    collision = deepcopy(control)
    collision["silk"][0].update(box=[9, 19, 12, 22], allowed_offsets_mm=[[0, 4], [0, 5], [0, 6]])
    repair = run(collision)
    assert len(repair["suggestions"]) == 3
    fixed = deepcopy(collision)
    fixed["revision"] = "SILK-TEST"
    fixed["change"] = {
        "option": "A",
        "user_ref": "模拟选择",
        "execution_ref": "模拟调整",
        "before_digest": repair["finish_digest"],
    }
    fixed["silk"][0]["box"] = repair["suggestions"][0]["box"]
    fixed["review"]["digest"] = fingerprint(s, fixed)
    assert assess(u, fixed, before=collision)["review_ready"]
    check("限高", "packages/U1/height_mm", 6, "限高")
    check("手册", "packages/U1/datasheet", "", "封装")
    check("测试点", "test_points/0/diameter_mm", 0.99, "ICT")
    check("差分中途测试", "test_points/2/type", "tap", "差分中途")
    check("关键网漏测", "test_points", [], "关键网络")
    check("ICT脱网", "test_points/0/xy", [18, 32], "同网铜")
    check("ICT重叠", "test_points/2/xy", [20, 20], "测试点重叠")
    check("耦合证据", "test_points/3/coupler_ref", "", "耦合结构")
    check("阻抗条", "fabrication/coupon_ref", "", "测试条")
    check("板厂确认", "fabrication/factory_ref", "", "板厂")
    check("板厚", "fabrication/thickness_mm", 1.2, "板厚")
    check("缺拼板", "panel", None, "缺拼板")
    check("拼板比例", "panel/size", [360, 190], "拼板尺寸")
    check("外框开口", "panel/closed", False, "拼板结构")
    check("不对称", "panel/symmetric", False, "拼板结构")
    check("工艺边", "panel/rail_mm", 2, "工艺边")
    check("波峰件边距", "panel/wave_edge_mm", 5, "波峰焊件")
    check("V切线距", "panel/cut/trace_mm", 0.39, "V-CUT")
    check("定位孔公差", "panel/holes/0/tolerance_mm", 0.06, "定位孔")
    check("防呆错位", "panel/holes/0/offset_mm", 3, "防呆")
    check("Mark净空", "panel/marks/0/clear_mm", 1.99, "Mark")
    check("Mark阻焊", "panel/marks/0/exposed", False, "Mark")
    check("缺复核证据", "review/checks", {}, "依据缺失")
    tab = {
        "count": 6,
        "plated": False,
        "diameter_mm": 0.6,
        "edge_gap_mm": 0.38,
        "gap_mm": 1.6,
        "bridge_mm": 1.6,
        "groups": 2,
        "step_mm": 55,
        "inward": True,
        "symmetric": True,
        "reinforced": True,
    }
    panel = dict(control["panel"], method="mouse_bites", tab=tab, high_reliability=True)
    assert run(dict(deepcopy(control), panel=panel))["review_ready"]
    check("邮票孔无铜", "panel", dict(panel, tab=dict(tab, plated=True)), "邮票孔")
    check("连接筋", "panel", dict(panel, tab=dict(tab, reinforced=False)), "邮票孔")
    for level in ("L1", "L2", "L3"):
        up = deepcopy(u)
        up["handoff"]["M08"]["rigor_level"] = level
        a = dict(deepcopy(control), panel=None)
        assert run(a, up)["review_ready"] == (level == "L1")
        a["drc_errors"] = 2
        assert not run(a, up)["review_ready"]
    up = deepcopy(u)
    up["handoff"]["M08"]["keepouts"]["areas"][0].update(block=["copper"], polygon=[20, 21, 27, 22])
    assert any("禁铜" in e["code"] for e in run(deepcopy(control), up)["issues"])
    bad = deepcopy(after)
    bad["silk"][0]["box"] = [9, 19, 12, 22]
    bad["review"]["digest"] = fingerprint(s, bad)
    assert not assess(u, bad, before=before)["comparison"]["resolved"]
    for key in ("cost_ref", "mechanical_ref", "electrical_ref"):
        sample = deepcopy(before)
        sample["stencil"][key] = ""
        assert not run(sample)["suggestions"]
    return {
        "fixture": passed,
        "before": failed["issues"],
        "candidates": failed["suggestions"],
        "blocked": blocked,
        "mock_native": native_test(s, control),
    }


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2, allow_nan=False))
