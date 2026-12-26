"""嘉立创 CLI 读回结果的独立核对。输入是 API 返回值，不打开工程文件。"""

import hashlib
import json
import math
from collections import Counter, defaultdict

from controller import loads
from m18_facts import net_map


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value, label):
    require(type(value) in (int, float) and math.isfinite(value), f"{label} 数值无效")
    return value


def name(value, label):
    require(isinstance(value, str) and value.strip(), f"{label} 缺失")
    return value


def signature(value):
    encoded = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf8")).hexdigest()


def details(rows, category="DRC"):
    """叶条目才计入总数。空组、计数矛盾或未知结构不作零错误处理。"""
    result = []
    require(isinstance(rows, list), f"未读到 {category} 明细")

    def visit(row, depth):
        require(isinstance(row, dict) and depth < 12, f"{category} 分组结构异常")
        if "list" in row:
            children = row["list"]
            require(isinstance(children, list) and children, f"{category} 缺少分组明细")
            start = len(result)
            for child in children:
                visit(child, depth + 1)
            if "count" in row:
                require(
                    type(row["count"]) is int and row["count"] == len(result) - start,
                    f"{category} 分组数量不符",
                )
        else:
            kind = (
                row.get("errorType")
                or row.get("rule")
                or row.get("ruleName")
                or row.get("type")
            )
            result.append(name(kind, category + " 违规类型"))

    for row in rows:
        visit(row, 0)
    return dict(sorted(Counter(result).items()))


def ratlines(page, fetch=None):
    """逐页核对飞线。即使总数为零，也要验证明细、游标和末页标记。"""
    total, seen, count, pages = None, set(), 0, 0
    while True:
        pages += 1
        require(
            isinstance(page, dict)
            and isinstance(page.get("items"), list)
            and type(page.get("hasMore")) is bool
            and pages <= 10000,
            "飞线分页返回异常",
        )
        if "total" in page:
            n = page["total"]
            require(
                type(n) is int and n >= 0 and total in (None, n),
                "飞线总数无效或发生变化",
            )
            total = n
        count += len(page["items"])
        if not page["hasMore"]:
            require(total is None or count == total, "飞线总数与明细不符")
            return count
        cursor = name(page.get("nextCursor"), "飞线下一页游标")
        require(
            fetch
            and cursor not in seen
            and page["items"]
            and (total is None or count < total),
            "飞线分页不完整或重复",
        )
        seen.add(cursor)
        page = fetch(cursor)


def changes(left, right):
    """按位号和引脚号确定唯一端点，保留前后网名，绝不合并大小写。"""
    result = []
    for ref in sorted(left.keys() | right.keys()):
        a, b = left.get(ref, {}), right.get(ref, {})
        for pin in sorted(a.keys() | b.keys()):
            if a.get(pin) != b.get(pin):
                result.append(
                    {"ref": ref, "pin": pin, "before": a.get(pin), "after": b.get(pin)}
                )
    return result


def records(source):
    """只接收 sys_FileManager.getDocumentSource 返回的 PCB 文档流。"""
    seen = set()
    lines = name(source, "PCB 文档源").rstrip().splitlines()
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        header, sep, body = line.partition("||")
        require(
            sep and (body.endswith("|") or index == len(lines) - 1), "文档源行被截断"
        )
        header, body = loads(header), loads(body.removesuffix("|"))
        require(
            isinstance(header, dict) and isinstance(body, dict), "文档源记录格式无效"
        )
        kind = name(header.get("type"), "图元类型")
        uid = header.get("id")
        require(
            isinstance(uid, (str, type(None))) and (kind, uid) not in seen,
            "图元标识重复或无效",
        )
        if not seen:
            require(
                kind == "DOCHEAD" and body.get("docType") == "PCB" and body.get("uuid"),
                "缺少 PCB 文档头",
            )
        seen.add((kind, uid))
        yield kind, uid, body
    require(seen, "没有 PCB 文档")


def compound(uid, kind, size):
    fields = loads(name(uid, kind))
    require(
        isinstance(fields, list) and len(fields) == size and fields[0] == kind,
        f"{kind} 关联键格式异常",
    )
    return fields[1:]


def stackup(stack, physical):
    layers = stack.get("layers") if isinstance(stack, dict) else None
    require(isinstance(layers, list) and layers, "没有叠层明细")
    result, ids = [], set()
    previous = None
    for layer in layers:
        uid = layer["layerId"]
        thickness = number(layer["thickness"], "层厚")
        kind = name(layer["kind"], "层类型")
        require(
            type(uid) is int and uid not in ids and thickness >= 0, "叠层重复或厚度无效"
        )
        z = layer.get("zIndex")
        require(
            type(z) is int and (previous is None or previous < z),
            "叠层顺序或层序号异常",
        )
        previous = z
        ids.add(uid)
        if kind in ("copper", "dielectric"):
            require(thickness > 0, "铜层或介质厚度缺失")
        result.append(
            [
                uid,
                kind,
                round(thickness, 7),
                layer.get("material"),
                layer.get("permittivity"),
                layer.get("lossTangent"),
            ]
        )
    require(any(r[1] == "copper" for r in result), "缺少铜层")
    different = sorted(ids ^ physical.keys())
    for layer in layers:
        uid = layer["layerId"]
        if uid in physical:
            actual = physical[uid]
            if (
                not math.isclose(
                    number(actual["thickness"], "文档层厚"),
                    layer["thickness"],
                    rel_tol=0,
                    abs_tol=1e-6,
                )
                or type(actual.get("zIndex")) is not int
                or any(
                    layer.get(k) != actual.get(k)
                    for k in ("material", "permittivity", "lossTangent", "zIndex")
                )
            ):
                different.append(uid)
    return result, sorted(different)


def geometry(rows, copper):
    """按网络保存可复查的布线几何。坐标、宽度、长度均为客户端 mil。"""
    by_net = defaultdict(lambda: {"lines": [], "vias": [], "arcs": [], "planes": []})
    owners, fills, holes, outlines = {}, {}, [], []
    for kind, uid, item in rows:
        if kind in ("LINE", "ARC") and item.get("layerId") in copper:
            net = item["netName"]
            a, b = (
                [number(item[end + axis], "线段坐标") for axis in "XY"]
                for end in ("start", "end")
            )
            width = number(item["width"], "线宽")
            require(width > 0 and type(item["layerId"]) is int, "走线层或线宽无效")
            if kind == "LINE":
                a, b = sorted((a, b))
                by_net[net]["lines"].append([item["layerId"], *a, *b, width])
            else:
                by_net[net]["arcs"].append(
                    [
                        item["layerId"],
                        *a,
                        *b,
                        width,
                        number(item.get("arcAngle", item.get("angle")), "圆弧角度"),
                    ]
                )
        elif kind == "VIA":
            via = [
                number(item[k], "过孔")
                for k in ("centerX", "centerY", "viaDiameter", "holeDiameter")
            ]
            require(0 < via[3] < via[2], "过孔内外径异常")
            by_net[item["netName"]]["vias"].append(
                [*via, name(item.get("viaType"), "过孔类型")]
            )
        elif kind == "POUR":
            owners[name(uid, "覆铜 ID")] = item
        elif kind == "POURED":
            (parent,) = compound(uid, "POURED", 2)
            require(parent not in fills, "覆铜结果归属重复")
            zones = item["pourFill"]
            require(isinstance(zones, list), "覆铜结果异常")
            fills[parent] = zones
        elif kind == "PAD" and item.get("plated") is False and item.get("hole"):
            hole = item["hole"]
            holes.append(
                [
                    number(item["centerX"], "安装孔 X"),
                    number(item["centerY"], "安装孔 Y"),
                    number(hole["width"], "孔宽"),
                    number(hole["height"], "孔高"),
                    hole["holeType"],
                ]
            )
        if kind in ("POLY", "LINE", "ARC") and item.get("layerId") == 11:
            outlines.append(signature(item))
    missing, plane_rows = [], []
    for uid, item in owners.items():
        zones = fills.get(uid, [])
        positive = [z for z in zones if z.get("fill") is True and z.get("path")]
        complete = bool(positive) and all(
            isinstance(z.get("path"), list)
            and z["path"]
            and type(z.get("fill")) is bool
            for z in zones
        )
        net, layer = item["netName"], item["layerId"]
        if not complete:
            missing.append([layer, net])
        plane_rows.append([layer, net, complete])
        # 跳过自动生成的填充区 ID，保留真实边界、挖空、层、所属网络与孤岛设置。
        shapes = sorted(
            signature([z["path"], z["fill"], z.get("strokeWidth")]) for z in zones
        )
        by_net[net]["planes"].append(
            [layer, signature([item["path"], item.get("keepIsland"), shapes])]
        )
    for key, route in by_net.items():
        require(isinstance(key, str), "布线网络名无效")
        for items in route.values():
            items.sort()
    return {
        "routes": dict(sorted(by_net.items())),
        "planes": sorted(plane_rows),
        "unfilled": sorted(missing),
        "orphan_fills": len(fills.keys() - owners.keys()),
        "holes": sorted(holes),
        "outlines": sorted(outlines),
        "silk": sorted(
            [b["layerId"], b["text"], b["x"], b["y"], b["angle"], b["mirror"]]
            for k, _, b in rows
            if k == "STRING" and b["layerId"] in (3, 4)
        ),
    }


def anchors_and_pads(rows):
    components = {uid: b for kind, uid, b in rows if kind == "COMPONENT"}
    refs, anchors, attrs = {}, {}, defaultdict(dict)
    for kind, _, b in rows:
        if (
            kind == "ATTR"
            and b.get("parentId") in components
            and b.get("key") in ("Designator", "Footprint", "Device")
        ):
            owner, field = b["parentId"], b["key"]
            require(field not in attrs[owner], "元件属性重复")
            attrs[owner][field] = b["value"]
    models = {}
    for uid, b in components.items():
        ref = name(attrs[uid].get("Designator"), "元件位号")
        require(ref not in anchors, "PCB 位号重复")
        refs[uid] = ref
        anchors[ref] = [number(b[k], ref) for k in ("x", "y", "layerId", "angle")]
        models[ref] = [attrs[uid].get(k) for k in ("Footprint", "Device")]
        models[ref].append((b.get("attrs") or {}).get("Name"))
    counts = defaultdict(Counter)
    pads, physical, conflicts = defaultdict(dict), 0, set()
    for kind, uid, b in rows:
        if kind == "PAD_NET":
            owner, pin, _ = compound(uid, kind, 4)
            require(
                owner in refs and isinstance(b.get("padNet"), str),
                "焊盘缺少所属器件或网名",
            )
            ref, net = refs[owner], b["padNet"]
            if not net and not pin:
                continue
            name(pin, "焊盘编号")
            # 同一逻辑脚可以有多个物理焊盘，例如 USB-C 接口的屏蔽脚。
            if pads[ref].setdefault(pin, net) != net:
                conflicts.add((ref, pin))
            counts[ref][(pin, net)] += 1
            physical += 1
    connected = {ref: {p: n for p, n in row.items() if n} for ref, row in pads.items()}
    return {
        "anchors": anchors,
        "models": models,
        "pads": connected,
        "pad_rows": physical,
        "pad_counts": {
            ref: [[p, n, count] for (p, n), count in sorted(c.items())]
            for ref, c in counts.items()
        },
        "conflicts": sorted(map(list, conflicts)),
    }


def pcb_readback(source, stack, netlist, expected_uuid=None):
    rows = list(records(source))
    if expected_uuid is not None:
        require(rows[0][2]["uuid"] == expected_uuid, "文档源与当前目标板不符")
    physical = {}
    for kind, uid, b in rows:
        if kind == "LAYER_PHYS":
            (layer,) = compound(uid, kind, 2)
            require(type(layer) is int and layer not in physical, "物理层号异常")
            physical[layer] = b
    layers, drift = stackup(stack, physical)
    geo = geometry(rows, {r[0] for r in layers if r[1] == "copper"})
    observed = anchors_and_pads(rows)
    pins = net_map(netlist, strict=True)
    nets = {n for table in pins.values() for n in table.values()}
    mismatch = changes(pins, observed.pop("pads"))
    mask = [b["boardColor"] for k, _, b in rows if k == "D3_ATTRIBUTE"]
    issues = {
        "layer_differences": drift,
        "pad_differences": mismatch,
        "pad_conflicts": observed.pop("conflicts"),
        "unfilled": geo.pop("unfilled"),
        "orphan_fills": geo.pop("orphan_fills"),
        "unknown_routes": sorted(geo["routes"].keys() - nets),
        "placement_only": sorted(observed["anchors"].keys() - pins.keys()),
        "netlist_only": sorted(pins.keys() - observed["anchors"].keys()),
    }
    return {
        **geo,
        **observed,
        "stack": layers,
        "pins": pins,
        "mask": mask,
        "issues": issues,
        "thickness_mm": round(math.fsum(r[2] for r in layers) * 0.0254, 5),
    }


def route_delta(before, after):
    """比较实体集合，交换线段绘制方向、记录顺序均不会产生误差。"""
    result = []
    for net in sorted(before.keys() | after.keys()):
        a, b = before.get(net, {}), after.get(net, {})
        delta = {}
        for kind in ("lines", "arcs", "vias", "planes"):
            old, new = (Counter(map(tuple, row.get(kind, []))) for row in (a, b))
            if old != new:
                delta[kind] = {
                    "removed": sum((old - new).values()),
                    "added": sum((new - old).values()),
                }
        if delta:
            result.append({"net": net, "changed": delta})
    return result


def board_delta(before, after):
    diff = {}
    a, b = before["anchors"], after["anchors"]
    for key in ("stack", "holes", "outlines", "mask"):
        if before[key] != after[key]:
            diff[key] = {"before": before[key], "after": after[key]}
    old, new = (Counter(map(tuple, row["silk"])) for row in (before, after))
    if old != new:
        diff["silk"] = {
            "removed": list((old - new).elements()),
            "added": list((new - old).elements()),
        }
    for key in ("anchors", "models", "pad_counts"):
        changes_by_ref = []
        for ref in sorted(a.keys() | b.keys()):
            old, new = before[key].get(ref), after[key].get(ref)
            if old != new:
                changes_by_ref.append({"ref": ref, "before": old, "after": new})
        if changes_by_ref:
            diff[key] = changes_by_ref
    for key, fn in (("pins", changes), ("routes", route_delta)):
        delta = fn(before[key], after[key])
        if delta:
            diff[key] = delta
    return diff


def net_relations(left, right, routes=()):
    """按两侧共同的端点分组。名称折叠只用于提示，绝不改变原始连接。"""
    forward = defaultdict(Counter)
    reverse = defaultdict(Counter)
    variants = defaultdict(set)
    seen = {}
    for label, mapping in (("schematic", left), ("pcb", right)):
        seen[label] = Counter(n for row in mapping.values() for n in row.values())
        for n in seen[label]:
            variants[n.casefold()].add(n)
    route_names = set(routes)
    for n in route_names:
        if n:
            variants[n.casefold()].add(n)
    for ref in left.keys() & right.keys():
        for pin in left[ref].keys() & right[ref].keys():
            a, b = left[ref][pin], right[ref][pin]
            forward[a][b] += 1
            reverse[b][a] += 1

    def groups(edges):
        return {
            key: dict(sorted(v.items()))
            for key, v in sorted(edges.items())
            if len(v) > 1
        }

    aliases = []
    for _, group in sorted(variants.items()):
        if len(group) > 1:
            aliases.append(
                [
                    {
                        "name": n,
                        "schematic": seen["schematic"][n],
                        "pcb": seen["pcb"][n],
                        "routed": n in route_names,
                    }
                    for n in sorted(group)
                ]
            )
    return {
        "splits": groups(forward),
        "merges": groups(reverse),
        "case_variants": aliases,
    }


def checked_board(pcb, schematic, erc, drc, rats, *, stable, positions=None):
    require(type(stable) is bool, "需明确本批次前后读回状态")
    require(type(rats) is int and rats >= 0, "飞线数量不合法")
    issues = dict(pcb["issues"])
    pins = net_map(schematic, strict=True)
    issues.update(net_relations(pins, pcb["pins"], pcb.get("routes", {})))
    issues.update(
        erc=details(erc, "ERC"),
        drc=details(drc),
        ratlines=rats,
        net_differences=changes(pins, pcb["pins"]),
        unstable=not stable,
    )
    if positions is not None:
        a, b = pcb["anchors"], positions

        def same(x, y):
            return (
                len(x) == len(y) == 4
                and x[2] == y[2]
                and abs(math.remainder(x[3] - y[3], 360)) < 1e-5
                and math.dist(x[:2], y[:2]) < 0.001
            )

        issues["anchor_differences"] = sorted(
            k
            for k in a.keys() | b.keys()
            if k not in a or k not in b or not same(a[k], b[k])
        )
    return {**pcb, "issues": issues, "clear": not any(issues.values())}
