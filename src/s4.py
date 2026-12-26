"""K21 高速接口。长度取 M07 铜线中心线，人工证据只检查引用是否齐备。"""
from collections import defaultdict
from math import isfinite

MIL = 0.0254
EPS = 1e-7
USB = {"USB", "Type-C"}
BUS = {"RMII", "RGMII"}
ALIASES = {"USB": "USB", "TYPEC": "Type-C", "USBC": "Type-C",
           "ETHERNET": "Ethernet", "以太网": "Ethernet", "MDI": "Ethernet",
           "RMII": "RMII", "RGMII": "RGMII"}


def check(ok, msg):
    if not ok:
        raise ValueError("S4 " + msg)


def positive(x):
    check(type(x) in (float, int) and isfinite(x) and x > 0, f"需要正数，收到 {x}")
    return x


def evidence(row, names):
    for name in names.split():
        value = row.get(name)
        check(isinstance(value, str) and value.strip(), "缺复核依据 " + name)


def detect(spec):
    from unicodedata import normalize
    key = normalize("NFKC",str(spec.get("protocol",""))).upper()
    key = "".join(c for c in key if c not in "-_ ‑–")
    if key.startswith(("TYPEC","USBC")) and key[4 if key.startswith("USBC") else 5:] in ("PD","USB2","USB3","2.0","3.0"):
        return "Type-C"
    if key in ("100BASETX","1000BASET","10BASET"):
        return "Ethernet"
    if key.startswith("USB") and key[3:4].isdigit():
        return "USB"
    return ALIASES.get(key)


def plan(source, pcb):
    nets = source["networks"]
    ports = pcb.get("s4", {})
    check(isinstance(ports, dict), "接口清单格式")
    covered = set()
    for port, p in ports.items():
        kind = p.get("kind")
        check(kind in USB | BUS | {"Ethernet"}, port + " 接口类型")
        evidence(p, "guide_ref")
        lanes = p.get("lanes", {})
        check(isinstance(lanes, dict), port + " 通道表")
        if kind in BUS:
            names = p.get("signals")
            check(isinstance(names, list) and len(names) >= 2 and p.get("clock") in names,
                  port + " 须含时钟和数据")
            if "limit_mil" in p:
                positive(p["limit_mil"])
            if kind == "RGMII" and p.get("limit_mil", 0) > (5 if p.get("strict") else 20):
                check(p.get("delay") in ("RXDLY", "TXDLY"), port + " 缺延时配置")
                evidence(p, "timing_ref")
        else:
            check(lanes and all(isinstance(pair, list) and len(pair) == 2 for pair in lanes.values()),
                  port + " 差分通道不完整")
            names = [n for pair in lanes.values() for n in pair]
            for a, b in lanes.values():
                check(nets.get(a, {}).get("pair") == b and nets.get(b, {}).get("pair") == a,
                      port + " 配对不符")
            if kind == "Type-C":
                mode = p.get("mode")
                check(mode in ("usb2", "full"), port + " 请明确 Type-C 数据模式")
                required = {"D"} if mode == "usb2" else {"D", "TX1", "TX2", "RX1", "RX2"}
                check(set(lanes) == required, port + " Type-C 通道缺失或模式不符")
                check(set(p.get("power", {})) == {"CC1", "CC2", "VBUS"}, port + " CC/VBUS")
                power = list(p["power"].values())
                check(len(set(power)) == 3 and set(power) <= nets.keys() and not set(power).intersection(names),
                      port + " CC/VBUS 映射")
                rate = positive(p.get("rate_gbps"))
                check(mode != "usb2" or rate <= 0.48, port + " USB2 模式与速率冲突")
                check(type(p.get("high_current")) is bool, port + " VBUS 工况未定")
                if mode == "full":
                    for lane in ("TX1", "TX2"):
                        check(75 <= positive(p.get("tx_nf", {}).get(lane)) <= 200, lane + " 耦合电容")
                check(not covered.intersection([p["power"]["CC1"], p["power"]["CC2"]]),
                      port + " CC 重复使用")
                covered.update(power)
        check(len(set(names)) == len(names) and not covered.intersection(names), port + " 通道重复")
        for n in names:
            check(n in nets, port + " 缺网络 " + n)
            proto = detect(nets[n])
            check(not proto or proto == kind or (kind == "Type-C" and proto == "USB"), n + " 协议不符")
            if kind not in BUS:
                rule = pcb["rules"]["impedance"].get(n, {})
                check(rule.get("target_ohm") == (90 if kind in USB else 100)
                      and positive(rule.get("tolerance_pct")) <= 10, n + " 阻抗规则")
            else:
                check(not nets[n].get("pair"), n + " 总线信号不能代替差分通道")
        covered.update(names)
    missing = sorted(n for n, spec in nets.items() if detect(spec) and n not in covered)
    check(not missing, "需在 M05 登记接口 " + ",".join(missing))
    return ports


def placement(ports, layout):
    for port, p in ports.items():
        row = layout.get("s4", {}).get(port, {})
        evidence(row, "reference_plane_ref")
        if p["kind"] in USB:
            evidence(row, "noise_clearance_ref")
        if p["kind"] == "Type-C":
            evidence(row, "contacts_ab_ref protection_order_ref solder_gap_ref pe_ref")
            if p["mode"] == "full":
                evidence(row, "tx_location_ref rx_source_ref")
            if p["high_current"]:
                evidence(row, "vbus_caps_ref")
        if p["kind"] == "Ethernet":
            evidence(row, "phy_rj45_ref isolation_ref magnetics_void_ref shell_ref crystal_ref termination_ref")
            if row.get("drive") == "voltage":
                evidence(row, "independent_caps_ref")
                check(positive(row.get("agnd_mil")) >= 20, port + " 模拟地连接")
            else:
                check(row.get("drive") == "current" and row.get("tap_v") in (2.5, 3.3)
                      and row.get("decouple_uf") == 0.1, port + " 中心抽头供电或去耦")
        if p["kind"] in BUS:
            evidence(row, "short_path_ref")


def clearance(p, copper, nets):
    from m07_geometry import nearby
    mates = {n: pair for pair in p["lanes"].values() for n in pair}
    for traces in copper.values():
        width = max((t[2] for t in traces), default=0)
        radius = max(50 * MIL, 4 * width) + width
        for (n, a, w), (m, b, v) in nearby([t for t in traces if t[0] in mates], traces, radius):
            if m in mates[n] or nets[m].get("kind") == "ground":
                continue
            limit = max(50 * MIL, 4 * w if p["kind"] == "Type-C" else 0)
            check(a.distance(b) - (w + v) / 2 + EPS >= limit, f"{n}/{m} 同层净距不足")


def routing(ports, record, nets):
    if not ports:
        return {}
    from m07_geometry import segment
    copper, lengths = defaultdict(list), defaultdict(float)
    routes = record["routes"]
    for n, route in routes.items():
        for t in route["tracks"]:
            line, length, *_ = segment(t)
            lengths[n] += length / MIL
            copper[t["layer"]].append((n, line, t["width"]))
    results = {}
    for port, p in ports.items():
        kind = p["kind"]
        row = record.get("s4", {}).get(port, {})
        evidence(row, "return_ref")
        if kind in BUS:
            names = p["signals"]
            check(all(lengths[n] > 0 for n in names), port + " 缺数据或时钟线")
            delta = max(abs(lengths[n] - lengths[p["clock"]]) for n in names)
            limit = p.get("limit_mil", 50 if kind == "RMII" else 5 if p.get("strict") else 20)
            check(delta <= limit + EPS, port + " 时钟偏差超限")
            evidence(row, "via_review_ref")
            results[port] = {"max_skew_mil": round(delta, 6), "limit_mil": limit}
            continue
        if kind in USB:
            evidence(row, "guard_ref bends_ref")
            clearance(p, copper, nets)
        else:
            evidence(row, "mdi_coupling_ref shell_clearance_ref")
        if kind == "Type-C":
            if p["rate_gbps"] >= 8:
                evidence(row, "center_exit_ref ground_vias_ref")
            for label, net in p["power"].items():
                if label == "VBUS" and not p["high_current"]:
                    continue
                tracks = routes[net]["tracks"]
                if label == "VBUS":
                    evidence(row, "mesh_ref")
                    check(tracks and min(t["width"] for t in tracks) + EPS >= 80 * MIL, port + " VBUS 线宽")
                else:
                    check(tracks and min(t["width"] for t in tracks) > positive(p.get("signal_mm")),
                          port + " CC 线宽")
        results[port] = {}
        for lane, (a, b) in p["lanes"].items():
            delta = abs(lengths[a] - lengths[b])
            check(delta <= 5 + EPS, lane + " 对内偏差超限")
            for n in (a, b):
                route = routes[n]
                target = 90 if kind in USB else 100
                check(lengths[n] and abs(positive(route.get("ohm")) - target) <= target / 10 + EPS,
                      n + " 阻抗或走线缺失")
                check(route.get("mid_testpoint") is False, n + " 中途测试点未排除")
                if kind in USB:
                    check(lengths[n] <= 1800 + EPS and len(route["vias"]) <= 2, n + " USB 长度或换层")
                    if route["vias"]:
                        evidence(row, "paired_return_ref")
                    if "meander" in route:
                        evidence(row, "near_pin_ref")
            results[port][lane] = {"length_mil": [round(lengths[n], 6) for n in (a, b)],
                                   "skew_mil": round(delta, 6)}
    return results
