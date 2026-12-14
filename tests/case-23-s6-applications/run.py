"""S6 合成专题矩阵与 M05、M06、M07、M08 独立入口回放。"""
from copy import deepcopy
import json
from pathlib import Path
import sys

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
import m05
import m06
import m07
import m08
import s1
import s2
import s6
from m06_geometry import polygon


def read(case, filename):
    return m05.read_json(next(CASE.parent.glob("case-" + case + "-*")) / filename)


def refs(topics, stage):
    return {t: dict.fromkeys(s6.TOPICS[t][stage].split() + (["standard", "datasheet"] if not stage else []),
                             "模拟复核记录") for t in topics}


def sample():
    nets = {"V": dict(kind="power"), "A": dict(kind="analog"), "RF": dict(kind="rf"),
            "CLK": dict(kind="clock"), "B0": dict(protocol="DDR4", length_group="B"),
            "B1": dict(protocol="DDR4", length_group="B")}
    for k, proto in (("P", "PCIe"), ("D", "MIPI-CSI")):
        nets[k+"+"] = dict(protocol=proto, pair=k+"-")
        nets[k+"-"] = dict(protocol=proto, pair=k+"+")
    src = dict(networks=nets, packages={"U": "模拟"}, pin_nets={"U": {"1": "V"}}, isolation=True)
    rows = refs(s6.TOPICS, 0)
    rows["pdn"]["rails"] = {"V": dict(drop_mv=dict(limit=80, estimate=72), ripple_mv=dict(limit=20, estimate=20))}
    rows["converter"]["errors_ppm"] = {"U": dict(limit=30, reference=10, noise=15, jitter=4)}
    rows["digital"]["limits_mil"] = {"B": 5}
    rows["pd"]["ports"] = ["J"]
    rows["pcie"].update(nets=["P+", "P-"], max_stub_mil=7)
    rows["display"]["nets"] = ["D+", "D-"]
    rows["rf"]["nets"] = ["RF"]
    for t in ("led", "switch"):
        rows[t]["heat"] = {"U": dict(loss_w=0.5, mm2_per_w=100, net="V")}
    imp = {n: dict(target_ohm=85 if n != "RF" else 50) for n in ("P+", "P-", "RF")}
    pcb = dict(s6=rows, rules=dict(impedance=imp))
    layout = dict(s6=refs(rows, 1), parts={"ANT": dict(role="antenna")})
    routes = {n: dict(split=False, vias=[dict(stub_mil=7)]) for n in ("P+", "P-")}
    for n, mil in (("B0", 100), ("B1", 105)):
        routes[n] = dict(split=False, tracks=[dict(a=[0, 0], b=[mil*0.0254, 0], width=0.2)])
    routing = dict(routes=routes, s6=refs(rows, 2))
    finish = dict(copper=[dict(id="L", layer=1, net="V", outline=[0, 0, 6, 10], voids=[[1, 1, 3, 6]]),
                          dict(id="S", layer=1, net="V", outline=[7, 0, 12, 10])],
                  s6={"led": {"U": ["L"]}, "switch": {"U": ["S"]}})
    return dict(src=src, pcb=pcb, ports={"J": {"kind": "Type-C"}}, flex={"kind": "rigid-flex"},
                layout=layout, routing=routing, finish=finish)


def check(data):
    p = s6.plan(data["src"], data["pcb"], data["ports"], data["flex"])
    s6.placement(p, data["layout"])
    return dict(active=p["active"], margins=p["margins"], skew=s6.routing(p, data["routing"]),
                thermal=s6.finish(p, data["finish"]))


def gates():
    sch, pcb = read("05", "m04.json"), read("05", "pcb.json")
    pcb["s6"] = refs(["pdn", "clock"], 0)
    pcb["s6"]["pdn"]["rails"] = {"VIN": sample()["pcb"]["s6"]["pdn"]["rails"]["V"]}
    gate = m05.assess(sch, pcb)
    assert gate["review_ready"], gate["issues"]
    p = gate["handoff"]["M07"]["S6"]
    assert p["active"] == ["clock", "pdn"]
    u, l = read("06", "m05.json"), read("06", "layout.json")
    u["handoff"]["M07"]["S6"] = p
    l["s6"] = refs(p["active"], 1)
    digest = m06.fingerprint(l, u, polygon(l["outline"]))
    for k in ("visual", "assembly", "review"):
        if k in l:
            l[k]["fingerprint"] = digest
    placed = m06.assess(u, l)
    assert placed["review_ready"] and placed["handoff"]["M07"]["S6"] == p
    u, r = read("07", "m06.json"), read("07", "routing.json")
    u["handoff"]["M07"]["S6"] = p
    r["s6"] = refs(p["active"], 2)
    for k in ("review", "visual"):
        r[k]["fingerprint"] = m07.digest(u, r)
    routed = m07.assess(u, r)
    assert routed["review_ready"], routed["issues"]
    f = read("08", "finish.json")
    f.pop("change", None)
    f["routing_digest"] = routed["routing_digest"]
    for e in f["events"]:
        e["routing_digest"] = routed["routing_digest"]
    f["review"]["digest"] = m08.fingerprint(routed["handoff"]["M08"], f)
    done = m08.assess(routed, f)
    assert done["review_ready"], done["issues"]
    assert done["handoff"]["M09"]["S6"]["plan"] == p
    assert "isolation" in s1.triggers({"schematic": {"handoff": {"isolation": True}}})
    assert "S6 电磁调试" in s2.triggers({"pcb_preflight": {"handoff": {"M07": {"S6": {"active": ["emc"]}}}}})
    return p["active"]


def main():
    data = sample()
    result = check(data)
    assert len(result["active"]) == 21
    assert result["margins"] == {"V/drop_mv": 8, "V/ripple_mv": 0, "U/ppm": 1}
    assert result["skew"] == {"B": 5}
    assert result["thermal"]["led/U"]["available_mm2"] == 50
    assert set(s6.detect({}, ["audio", "precision", "coexistence"])) == {
        "audio", "precision", "coexistence", "converter", "analog", "rf"}
    assert set(s6.detect(data["src"]["networks"])) >= {"memory", "digital", "display", "pcie", "rf"}
    rejected = []

    def reject(path, val, reason):
        d = deepcopy(data)
        obj = d
        *keys, field = path.split(".")
        for key in keys:
            obj = obj[int(key) if isinstance(obj, list) else key]
        obj[field] = val
        try:
            check(d)
        except ValueError as exc:
            assert reason in str(exc), (path, exc)
            rejected.append(str(exc))
        else:
            raise AssertionError(path)

    for t, stages in s6.TOPICS.items():
        for area, names in zip(("pcb", "layout", "routing"), stages):
            key = names.split()[0]
            reject(f"{area}.s6.{t}.{key}", "", f"{t} 缺少 {key}")
    reject("pcb.s6.emc.standard", "", "standard")
    reject("pcb.s6.analog.datasheet", "", "datasheet")
    reject("pcb.s6.pdn.rails", {}, "电源树")
    reject("pcb.s6.pdn.rails.V.drop_mv.estimate", 81, "超预算")
    reject("pcb.s6.pdn.rails.V.ripple_mv.estimate", 21, "超预算")
    reject("pcb.s6.converter.errors_ppm.U.jitter", 6, "超预算")
    reject("src.isolation", False, "S1")
    reject("ports", {}, "S4")
    reject("flex", {}, "S5")
    reject("src.networks.B1.length_group", "", "时序")
    reject("pcb.s6.digital.limits_mil.B", 4, "等长偏差")
    reject("routing.routes.B1.split", True, "存储器")
    reject("pcb.rules.impedance.RF.target_ohm", 49, "阻抗")
    reject("layout.parts", {}, "天线")
    reject("pcb.rules.impedance.P+.target_ohm", 101, "阻抗")
    reject("routing.routes.P+.vias", [dict(stub_mil=7.1)], "残桩")
    reject("routing.routes.P-.split", True, "分割")
    reject("pcb.s6.display.nets", ["D+"], "覆盖")
    reject("finish.s6.led.U", ["S"], "重复分配")
    reject("finish.copper.0.voids", [[1, 1, 4, 6]], "散热铜不足")
    reject("pcb.s6.led.heat.U.net", "RF", "散热网络")
    return dict(data_kind="fixture", gates=gates(), **result, rejected=rejected)


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2))
