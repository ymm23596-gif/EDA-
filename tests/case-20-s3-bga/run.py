"""K20 局部几何与制造交接回归。"""

import json
import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from m05 import check_stack
from s3 import CASE, example, manufacture, plan, routing


def ring_check():
    from m07_geometry import Geometry
    from s3 import CASE, plan, routing

    d = json.loads((CASE / "input.json").read_text(encoding="utf8"))
    s = {
        **d["source"],
        **d["pcb"],
        "parts": d["parts"],
        "S3": plan(d["source"], d["pcb"]),
    }
    s["keepouts"] = {
        "outline": [0, 0, 20, 20],
        "holes": [],
        "areas": [],
        "edge_mm": {"default": 1, "sensitive": 2, "high_speed": 3},
    }
    s["guard_nets"] = []
    s["parts"]["U1"]["role"] = "mcu"
    s["parts"]["J1"] = {"role": "connector", "pads": {"1": [13, 10.325]}}
    s["pin_nets"]["J1"] = {"1": "IO"}
    net = d["routes"]["IO"]
    net["pads"].append(
        {"ref": "J1", "pin": "1", "width": 0.3, "layer": 3, "xy": [13, 10.325]}
    )
    results = routing(s, d["routes"])
    for qualified in [False, True]:
        issues = []
        g = Geometry(s, issues)
        if qualified:
            g.bga_vias = {(r["net"], tuple(r["via_xy"]), *r["span"]) for r in results}
        connected, _ = g.net("IO", net)
        assert connected and (
            not issues if qualified else issues == ["IO 孔径或环宽不合格"]
        )


def run():
    ring_check()
    raw = json.loads((CASE / "input.json").read_text(encoding="utf8"))

    def evaluate(d):
        plans = plan(d["source"], d["pcb"])
        return routing(
            {**d["source"], **d["pcb"], "parts": d["parts"], "S3": plans}, d["routes"]
        )

    a = example()
    assert a["球位"][0]["gap_mm"] == 0.209619 and a["方案"]["U1"]["capacity"] == 1
    issues = []
    check_stack(raw["pcb"]["stack"], raw["source"]["process"], True, issues)
    assert not issues
    rejected = []

    def reject(label, fn):
        try:
            fn()
        except ValueError:
            rejected.append(label)
        else:
            raise AssertionError(label)

    def change(base, path, v):
        d = deepcopy(base)
        obj = d
        *steps, k = path.split(".")
        for step in steps:
            obj = obj[int(step) if step.isdigit() else step]
        obj[int(k) if k.isdigit() else k] = v
        reject(path, lambda: evaluate(d))

    for path, v in [
        ("pcb.bga", {}),
        ("pcb.bga.U1.pitch_mm", 0.7),
        ("pcb.bga.U1.between", 2),
        ("pcb.stack.layers", raw["pcb"]["stack"]["layers"][:-1]),
        ("source.process.special", []),
        ("pcb.vias.0.pad_mm", 0.23),
        ("pcb.factory.exceptions", {}),
        ("pcb.bga.U1.stub_limit_mil", 10),
        ("pcb.bga.U1.balls", {}),
        ("parts.U1.pads.A2", [10.7, 10]),
        ("parts.U1.bga", False),
        ("routes.IO.tracks.0.width", 0.16),
        ("routes.IO.tracks.0.neck.taper_deg", 31),
        ("routes.IO.tracks.0.neck.pad_via_gap_mm", 0.3),
        ("routes.IO.tracks.0.b", [10.3, 10.3]),
        ("routes.IO.vias.0.stub_mil", 8),
        ("routes.IO.pads.0.width", 0.25),
    ]:
        change(raw, path, v)
    for pitch, count in ((1, 4), (1.2, 4), (0.8, 6)):
        d = deepcopy(raw)
        d["source"]["process"]["layers"] = count
        pcb = d["pcb"]
        pcb["stack"]["layers"] = pcb["stack"]["layers"][:count]
        pcb["vias"][0].update(kind="PTH", drill_mm=0.3, pad_mm=0.6)
        pcb["bga"]["U1"].update(
            pitch_mm=pitch, mode="对角", between=2 if pitch >= 1 else 1
        )
        assert plan(d["source"], pcb)["U1"]["goal"] == (2 if pitch >= 1 else 1)
    d = deepcopy(raw)
    d["pcb"]["bga"]["U1"].update(pitch_mm=0.5, between=0, pad_mm=0.2)
    d["pcb"]["vias"][0].update(kind="laser", filled_plated=True)
    reject("0.5 mm 净距不足", lambda: plan(d["source"], d["pcb"]))

    def inpad(pitch):
        d = deepcopy(raw)
        pcb = d["pcb"]
        v = pcb["vias"][0]
        v.update(
            kind="laser",
            in_pad=True,
            sequential=True,
            filled_plated=True,
            planarized=True,
        )
        pcb["bga"]["U1"].update(
            pitch_mm=pitch,
            pad_mm=0.3 if pitch == 0.4 else 0.24,
            mode="盘中孔",
            hdi_order=1,
            fill="填铜",
            between=0,
            escape_layers=[1, 3],
            island_review="模拟参考面",
        )
        d["parts"]["U1"]["pads"]["A2"] = [10 + pitch, 10]
        r = d["routes"]["IO"]
        r["vias"] = [dict(v, xy=[10, 10], span=[1, 2], stub_mil=0)]
        r["pads"][0]["width"] = pcb["bga"]["U1"]["pad_mm"]
        r["tracks"] = [{"layer": 1, "a": [10, 10], "b": [9, 10], "width": 0.1}]
        r.update(split=False, center_island=False)
        pcb["rules"]["impedance"] = {"IO": {"target_ohm": 50}}
        return d

    via = inpad(0.4)
    for path, v in [
        ("pcb.factory.fills", []),
        ("pcb.vias.0.sequential", False),
        ("pcb.vias.0.planarized", False),
        ("pcb.vias.0.filled_plated", False),
        ("pcb.bga.U1.hdi_order", 2),
        ("routes.IO.vias.0.xy", [10, 10.1]),
        ("routes.IO.vias.0.span", [1, 3]),
        ("source.rigor_level", "L1"),
    ]:
        change(via, path, v)
    assert evaluate(via)[0]["offset_mm"] == 0
    tiny = inpad(0.35)
    assert evaluate(tiny)[0]["offset_mm"] == 0
    change(tiny, "routes.IO.center_island", True)
    change(tiny, "pcb.stack.layers.1.continuous", False)
    change(tiny, "pcb.rules.impedance.IO.target_ohm", 90)
    change(tiny, "pcb.stack.layers", tiny["pcb"]["stack"]["layers"][:-1])
    state = {
        "pcb_preflight": {"handoff": {"M07": {"S3": plan(via["source"], via["pcb"])}}}
    }
    reject("制造备注", lambda: manufacture(state, {"bga_fill": {"U1": "填树脂"}}))
    assert manufacture(state, {"bga_fill": {"U1": "填铜"}}) == {"U1": "填铜"}
    return {"局部复核": a, "拒绝项": rejected, "盘中孔偏移mm": 0, "真实工程": False}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
