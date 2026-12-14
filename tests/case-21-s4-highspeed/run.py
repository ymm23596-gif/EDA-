"""K21 合成边界检查，覆盖各类配置及 M07 实际调用。"""
import json
import sys
from pathlib import Path
from copy import deepcopy

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
import s4
import m07


def fixture(kind, full=False):
    p = dict(kind=kind, guide_ref="模拟指南")
    nets, routes, rules = {}, {}, {}
    layout = dict.fromkeys(("reference_plane_ref noise_clearance_ref contacts_ab_ref protection_order_ref "
                            "solder_gap_ref pe_ref tx_location_ref rx_source_ref vbus_caps_ref phy_rj45_ref "
                            "isolation_ref magnetics_void_ref shell_ref crystal_ref termination_ref short_path_ref").split(), "模拟")
    layout.update(drive="current", tap_v=3.3, decouple_uf=0.1)
    proof = dict.fromkeys(("return_ref via_review_ref guard_ref bends_ref mdi_coupling_ref shell_clearance_ref "
                           "center_exit_ref ground_vias_ref mesh_ref").split(), "模拟")

    def trace(n, mil, y, width=0.2):
        nets[n] = dict(protocol=kind)
        routes[n] = dict(tracks=[dict(layer=1, a=[0, y], b=[mil * s4.MIL, y], width=width)],
                         vias=[], mid_testpoint=False)

    if kind in s4.BUS:
        p.update(signals=["CLK", "DATA"], clock="CLK")
        trace("CLK", 500, 0)
        trace("DATA", 550 if kind == "RMII" else 520, 3)
    else:
        p["lanes"] = {}
        for i, lane in enumerate(["D", "TX1", "TX2", "RX1", "RX2"] if full else ["D"]):
            a, b = p["lanes"][lane] = [lane + "+", lane + "-"]
            for j, n in enumerate([a, b]):
                trace(n, 1800 - j * 5, i * 4 + j * 0.5)
                nets[n]["pair"] = b if not j else a
                routes[n]["ohm"] = 100 if kind == "Ethernet" else 90
                rules[n] = dict(target_ohm=routes[n]["ohm"], tolerance_pct=10)
        if kind == "Type-C":
            p.update(mode="full" if full else "usb2", rate_gbps=10 if full else 0.48,
                     signal_mm=0.15, tx_nf=dict(TX1=75, TX2=200), high_current=True,
                     power={n: n for n in ("CC1", "CC2", "VBUS")})
            for i, n in enumerate(p["power"]):
                trace(n, 100, 30 + i * 4, 2.032 if i == 2 else 0.25)
    return dict(networks=nets, rules=dict(impedance=rules), s4={"J": p},
                layout={"s4": {"J": layout}}, record=dict(routes=routes, s4={"J": proof}))


def run(data):
    ports = s4.plan(data, data)
    s4.placement(ports, data["layout"])
    return s4.routing(ports, data["record"], data["networks"])


def test():
    samples = {k: fixture(k) for k in sorted(s4.USB | s4.BUS | {"Ethernet"})}
    samples["full"] = fixture("Type-C", True)
    results = {k: run(v) for k, v in samples.items()}
    rejected = []

    def reject(k, key, value, expected):
        d = deepcopy(samples[k])
        obj = d
        *path, field = key.split(".")
        for token in path:
            obj = obj[int(token) if token.isdigit() else token]
        obj[field] = value
        try:
            run(d)
        except ValueError as exc:
            assert expected in str(exc), exc
            rejected.append([k, key, str(exc)])
        else:
            raise AssertionError(key)

    usb = "record.routes.D+."
    reject("USB", "s4", {}, "登记")
    reject("USB", "rules.impedance.D+.target_ohm", 100, "阻抗")
    reject("USB", usb+"ohm", 99.1, "阻抗")
    reject("USB", usb+"vias", [1, 2, 3], "换层")
    reject("USB", usb+"vias", [1], "paired_return")
    reject("USB", usb+"tracks.0.b", [45, 0], "偏差")
    reject("USB", usb+"mid_testpoint", True, "测试点")
    reject("USB", "record.s4.J.guard_ref", "", "guard")
    reject("full", "s4.J.tx_nf.TX1", 74, "耦合")
    reject("full", "s4.J.lanes", {"D": ["D+", "D-"]}, "缺失")
    reject("full", "record.routes.CC1.tracks.0.width", 0.15, "CC")
    reject("full", "record.routes.VBUS.tracks.0.width", 2, "VBUS")
    reject("full", "record.routes.CC1.tracks.0.b", [2, 0], "净距")
    reject("full", "record.s4.J.ground_vias_ref", "", "ground_vias")
    reject("Type-C", "layout.s4.J.contacts_ab_ref", "", "contacts")
    reject("Type-C", "s4.J.rate_gbps", 10, "速率冲突")
    reject("Ethernet", "layout.s4.J.tap_v", 5, "抽头")
    reject("Ethernet", "layout.s4.J.magnetics_void_ref", "", "magnetics")
    reject("Ethernet", usb+"ohm", 89, "阻抗")
    reject("RMII", "record.routes.DATA.tracks.0.b", [14, 3], "时钟偏差")
    reject("RGMII", "s4.J.strict", True, "时钟偏差")
    reject("RGMII", "s4.J.limit_mil", 21, "延时")
    phy = samples["Ethernet"]
    phy["layout"]["s4"]["J"].update(drive="voltage", independent_caps_ref="模拟", agnd_mil=20)
    run(phy)
    reject("Ethernet", "layout.s4.J.agnd_mil", 19, "模拟地")
    previous = CASE.parent / "case-07-m07-routing"
    u = m07.read_json(previous / "m06.json")
    r = m07.read_json(previous / "routing.json")
    u["handoff"]["M07"]["S4"] = {"J": {"kind": "USB", "guide_ref": "模拟", "lanes": {"D": ["D_P", "D_N"]}}}
    r["s4"] = samples["USB"]["record"]["s4"]
    for n in ("D_P", "D_N"):
        r["routes"][n]["mid_testpoint"] = False
    for key in ("visual", "review"):
        r[key]["fingerprint"] = m07.digest(u, r)
    report = m07.assess(u, r)
    assert not report["review_ready"] and any("USB 长度" in i for i in report["issues"]), report["issues"]
    return {"data_kind": "fixture", "results": results, "rejected": rejected,
            "M07": "案例 07 的 60 mm 合成 USB 线启用 S4 后超长，已阻止放行"}


if __name__ == "__main__":
    print(json.dumps(test(), ensure_ascii=False, indent=2))
