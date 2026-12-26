"""S6 应用专题。每个专题分方案、布局和布线三组证据，量化项另行核算。"""
from math import isfinite
from collections import defaultdict

# 键为工程输入中的稳定标识，值按 M05、M06、M07 排列。
TOPICS = {
    "pdn": ("K4 K5 power_tree", "K19", "K8"),
    "analog": ("K9", "agnd", "guard_ring"),
    "converter": ("accuracy_basis", "avdd", "sampling_clock"),
    "clock": ("K9", "crystal_six", "reset_rc"),
    "digital": ("K16 K17", "reference_plane", "K8 length_groups"),
    "memory": ("K20 timing", "reference_plane", "length_groups"),
    "rf": ("K5 K16 cpwg", "antenna_void", "K9"),
    "industrial": ("S1", "isolation_band", "K9"),
    "motor": ("bridge_rc", "bus_decoupling", "power_ground"),
    "switch": ("derating", "thermal_path", "heat_calculation"),
    "pd": ("S4 pd_levels", "connector", "cc_vbus"),
    "poe": ("class_802_3bt detection_resistor", "transformer", "isolation"),
    "pcie": ("impedance", "reference_plane", "stub_control"),
    "display": ("pairs", "esd_array", "differential"),
    "rigid_flex": ("S5", "transition", "bend"),
    "precision": ("reference", "agnd", "guard_ring"),
    "audio": ("adc_dac", "avdd", "ground_partition"),
    "led": ("constant_current", "thermal_path", "heat_calculation"),
    "bms": ("sampling_accuracy", "sense", "protection_sequence"),
    "coexistence": ("isolation", "antenna_spacing", "filter"),
    "emc": ("K19", "noise_path", "correction"),
}
DEPENDENCIES = {"precision": "analog", "industrial": "analog", "audio": "converter",
                "memory": "digital", "coexistence": "rf"}
KINDS = {"power": "pdn", "analog": "analog", "clock": "clock", "crystal": "clock",
         "reset": "clock", "rf": "rf"}
PROTOCOLS = {"ADC": "converter", "DAC": "converter", "USBPD": "pd", "USBCPD": "pd",
             "POE": "poe", "PCIE": "pcie", "420MA": "industrial", "BMS": "bms",
             "MIPICSI": "display", "MIPIDSI": "display"}


def check(condition, reason):
    if not condition:
        raise ValueError("S6 " + reason)


def number(x, positive=False):
    check(type(x) in (float, int) and isfinite(x) and (x > 0 if positive else x >= 0),
          f"数值无效 {x}")
    return x


def protocol(spec):
    name = str(spec.get("protocol", "")).upper().replace("-", "").replace(" ", "")
    name=name.replace("_","").replace("–","")
    if name.startswith(("MIPICSI","MIPIDSI")):
        return "display"
    if name.startswith(("PCIE","PCIEXPRESS")):
        return "pcie"
    if name in ("TYPECPD","USBPOWERDELIVERY"):
        return "pd"
    return "memory" if name.startswith(("DDR", "LPDDR")) else PROTOCOLS.get(name)


def detect(nets, applications=(), flex=None):
    check(isinstance(applications, (list, tuple)), "applications 应为专题列表")
    active = set(applications)
    for spec in nets.values():
        active.update(filter(None, (KINDS.get(spec.get("kind")), protocol(spec))))
        if spec.get("length_group") or spec.get("high_speed") and spec.get("kind") == "digital":
            active.add("digital")
    if flex and flex["kind"] == "rigid-flex":
        active.add("rigid_flex")
    check(active <= TOPICS.keys(), f"未知专题 {sorted(active-TOPICS.keys())}")
    active.update(v for k, v in DEPENDENCIES.items() if k in active)
    return sorted(active)


def evidence(active, rows, index):
    for topic in active:
        keys = TOPICS[topic][index].split()
        if index == 0:
            keys += ["datasheet", "standard"]
        for k in keys:
            ref = rows.get(topic, {}).get(k)
            check(isinstance(ref, str) and ref.strip(), f"{topic} 缺少 {k} 依据")


def budget(values, name, parts):
    limit = number(values["limit"], True)
    from engineering import exact
    used = sum(exact(number(values[k])) for k in parts)
    check(used <= exact(limit), name + " 超预算")
    return float(exact(limit)-used)


def plan(source, pcb, ports, flex):
    nets = source["networks"]
    rows = pcb.get("s6", {})
    check(isinstance(rows, dict), "专题表格式")
    active = detect(nets, [*source.get("applications", []), *rows], flex)
    if not active:
        return {}
    evidence(active, rows, 0)
    margins = {}
    if "pdn" in active:
        rails = rows["pdn"]["rails"]
        expected = {n for n, s in nets.items() if s.get("kind") == "power"}
        check(rails and set(rails) == expected, "电源树须覆盖全部电源网络")
        for n, r in rails.items():
            for key in ("drop_mv", "ripple_mv"):
                margins[n + "/" + key] = budget(r[key], n + key, ["estimate"])
    if "converter" in active:
        devices = rows["converter"]["errors_ppm"]
        check(devices and set(devices) <= source["packages"].keys(), "转换器位号")
        for ref, costs in devices.items():
            margins[ref+"/ppm"] = budget(costs, ref, ["reference", "noise", "jitter"])
    if "rigid_flex" in active:
        check(flex and flex["kind"] == "rigid-flex", "须完成 S5 刚挠叠层检查")
    if "pd" in active:
        ids = rows["pd"]["ports"]
        check(ids and all(ports.get(i, {}).get("kind") == "Type-C" for i in ids), "须匹配 S4 Type-C 端口")
    if "industrial" in active or "poe" in active:
        check(source.get("isolation") is True, "回到 M04 声明 isolation 并执行 S1")
    for topic in ("switch", "led"):
        if topic in active:
            loads = rows[topic]["heat"]
            check(loads and set(loads) <= source["packages"].keys(), topic+" 散热位号")
            for ref, load in loads.items():
                check(load["net"] in source["pin_nets"][ref].values() and load["net"] in nets,
                      ref+" 未连接散热网络")
                number(load["loss_w"], True)
                number(load["mm2_per_w"], True)
    groups = defaultdict(list)
    for n, s in nets.items():
        if s.get("length_group"):
            groups[s["length_group"]].append(n)
        if protocol(s) == "memory" or s.get("high_speed") and s.get("kind") == "digital":
            check(s.get("length_group"), n + " 缺时序等长组")
    if "digital" in active:
        limits = rows["digital"]["limits_mil"]
        check(groups and set(groups) == set(limits), "等长组未完整覆盖")
        for group, members in groups.items():
            check(len(members) >= 2, group + " 等长组不足两条线")
            number(limits[group], True)
    for topic in ("rf", "pcie", "display"):
        if topic not in active:
            continue
        names = set(rows[topic]["nets"])
        required = {n for n, s in nets.items() if KINDS.get(s.get("kind")) == topic or protocol(s) == topic}
        check(names and required <= names <= nets.keys(), topic + " 网络覆盖不符")
        for n in sorted(names):
            spec = nets[n]
            if topic != "rf":
                mate = spec.get("pair")
                check(mate in names and mate != n and nets[mate].get("pair") == n, n+" 缺差分配对")
            if topic != "display":
                target = pcb["rules"]["impedance"].get(n, {}).get("target_ohm")
                check(target == 50 if topic == "rf" else 85 <= number(target) <= 100, n+" 阻抗目标")
        if topic == "pcie":
            number(rows[topic]["max_stub_mil"])
    return {"active": active, "topics": rows, "margins": margins, "groups": dict(groups)}


def placement(p, layout):
    evidence(p["active"], layout.get("s6", {}), 1)
    if "rf" in p["active"]:
        check(any(part.get("role") == "antenna" for part in layout["parts"].values()), "缺天线禁布对象")


def routing(p, record):
    from m07_geometry import segment, MIL
    evidence(p["active"], record.get("s6", {}), 2)
    routes, rows, results = record["routes"], p["topics"], {}
    for group, names in p["groups"].items():
        lengths = [sum(segment(t)[1] for t in routes[n]["tracks"])/MIL for n in names]
        skew = max(lengths)-min(lengths)
        check(min(lengths) > 0 and skew <= rows["digital"]["limits_mil"][group]+1e-7,
              group+" 等长偏差超限")
        results[group] = round(skew, 6)
        if "memory" in rows:
            check(all(routes[n].get("split") is False for n in names), group+" 存储器参考面")
    if "pcie" in rows:
        for n in rows["pcie"]["nets"]:
            route = routes[n]
            check(route.get("split") is False, n+" 参考面分割")
            check(all(number(v["stub_mil"]) <= rows["pcie"]["max_stub_mil"] for v in route["vias"]),
                  n+" 残桩超限")
    return results


def finish(p, record):
    from m06_geometry import polygon
    from shapely import union_all
    copper = {a["id"]: a for a in record["copper"]}
    used, results = set(), {}
    for topic in ("switch", "led"):
        if topic not in p["active"]:
            continue
        loads = p["topics"][topic]["heat"]
        check(loads, topic+" 缺热耗散对象")
        for ref, load in loads.items():
            ids = record.get("s6", {}).get(topic, {}).get(ref, [])
            check(ids and set(ids) <= copper.keys() and not used.intersection(ids), ref+" 铜区缺失或重复分配")
            used.update(ids)
            shapes = defaultdict(list)
            for key in ids:
                area = copper[key]
                check(area["net"] == load["net"], ref+" 散热网络不符")
                shape = polygon(area["outline"])
                for void in area.get("voids", []):
                    shape = shape.difference(polygon(void))
                shapes[area["layer"]].append(shape)
            actual = sum(union_all(items).area for items in shapes.values())
            required = number(load["loss_w"], True)*number(load["mm2_per_w"], True)
            check(actual + 1e-7 >= required, ref+" 散热铜不足")
            results[topic+"/"+ref] = {"required_mm2": required, "available_mm2": round(actual, 6)}
    return results


if __name__ == "__main__":
    import json
    print(json.dumps({k: {f"M0{i}": v.split() for i, v in enumerate(parts, 5)}
                      for k, parts in TOPICS.items()}, ensure_ascii=False, indent=2))
