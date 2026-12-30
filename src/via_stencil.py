"""单层焊盘的钻孔投影和助焊层关系。不生成制造文件，不授予放行。"""

from collections import Counter, defaultdict

from native_checks import number, require

HITS = {"inside", "inner_margin", "intersect"}


def _mask(p):
    m = p["mask"] or {}
    value = m.get("topPasteMask" if p["layer"] == 1 else "bottomPasteMask")
    return None if value is None else number(value, "助焊层扩展")


def _edges(layout):
    """以同一器件、同一面和真实相交面积关联。分块和叠画用并集，不重复计数。"""
    from shapely.ops import unary_union

    groups = defaultdict(list)
    holes = defaultdict(list)
    for key, p in layout.placed.pads.items():
        if p["layer"] in (1, 2):
            groups[(p["owner"], p["layer"])].append(key)
        elif p["layer"] == 12:
            holes[p["owner"]].append(key)
    links = defaultdict(list)
    union = {}
    problems = []
    multilayer = []
    for group, polys in layout.apertures.items():
        for ident, geo in polys.items():
            touch = [
                key
                for key in groups.get(group, [])
                if geo.intersection(layout.lands[key]).area > 1e-7
            ]
            through = [
                k
                for k in holes[group[0]]
                if geo.intersection(layout.lands[k]).area > 1e-7
            ]
            all_contacts = sorted(touch + through)
            item = {
                "component": group[0],
                "ref": layout.placed.components[group[0]][0],
                "side": group[1],
                "opening": ident,
                "contacts": all_contacts,
            }
            if through:
                enclosing = unary_union([layout.lands[k] for k in through])
                p = [layout.placed.pads[k] for k in through]
                multilayer.append(
                    dict(
                        **item,
                        through=through,
                        numbers=[z["pin"] for z in p],
                        slots=[z["hole"] for z in p],
                        area_mil2=geo.area,
                        outline_fraction=geo.intersection(enclosing).area / geo.area,
                    )
                )
            if len(all_contacts) != 1:
                problems.append(item)
            for k in touch:
                links[k].append((ident, geo, len(all_contacts)))
    rows = []
    for group, pids in groups.items():
        for key in pids:
            p = layout.placed.pads[key]
            mask = _mask(p)
            land = layout.lands[key]
            polys = links.get(key, [])
            shrink = mask is not None and mask < 0 and land.buffer(mask).is_empty
            if not polys and not shrink and mask is not None:
                continue
            row = {
                "id": key,
                "ref": p["ref"],
                "pin": p["pin"],
                "layer": p["layer"],
                "mask": mask,
                "nominal_collapses": shrink,
                "apertures": [a for a, g, _ in polys],
                "bounding_only": key in layout.bounds,
                "shared": any(n > 1 for _, _, n in polys),
            }
            if polys:
                merged = unary_union([g for _, g, _ in polys])
                union[key] = merged
                shared_area = sum(g.area for _, g, _ in polys) - merged.area
                covered = land.intersection(merged).area
                row.update(
                    union_area_mil2=merged.area,
                    land_area_mil2=land.area,
                    matched_area_mil2=covered,
                    outside_mil2=max(0.0, merged.area - covered),
                    repeated_mil2=max(0.0, shared_area),
                    overlap=shared_area > 1e-6,
                    combined_fraction=merged.area / land.area,
                    coverage_fraction=covered / land.area,
                )
            row["state"] = (
                "missing_shape"
                if shrink and not polys
                else (
                    "independent"
                    if shrink
                    else ("mask_unknown" if mask is None else "combined_review")
                )
            )
            rows.append(row)
    return rows, problems, union, multilayer


def _category(d, drill, outer, t, bound):
    if bound:
        return "bounding_only"
    if d < -drill - t:
        return "inside"
    if d <= -drill + t:
        return "inner_margin"
    if d < drill - t:
        return "intersect"
    if d <= drill + t:
        return "hole_margin"
    if d < outer - t:
        return "ring_only"
    return "outer_margin"


def examine(layout):
    from shapely import Point, STRtree

    placed = layout.placed
    stk, ambiguities, apertures, multi = _edges(layout)
    keys = [k for k, p in placed.pads.items() if p["layer"] in (1, 2)]
    require(keys, "没有可扫描的单层焊盘")
    tree = STRtree([layout.lands[k] for k in keys])
    t = layout.uncertainty
    rows = []
    for uid, v in sorted(layout.drills.items()):
        pt = Point(*v["xy"])
        drill, outer = v["hole"] / 2, v["outer"] / 2
        require(t < drill, "误差带过大，无法分辨过孔")
        for key in sorted(
            keys[i] for i in tree.query(pt, predicate="dwithin", distance=outer + t)
        ):
            pad = placed.pads[key]
            g = layout.lands[key]
            dist = g.distance(pt) if not g.contains(pt) else -g.boundary.distance(pt)
            kind = _category(dist, drill, outer, t, key in layout.bounds)
            candidate = {
                "via": uid,
                "ref": pad["ref"],
                "pin": pad["pin"],
                "pad": key,
                "layer": pad["layer"],
                "xy": v["xy"],
                "pad_xy": pad["xy"],
                "net": v["net"],
                "pad_net": pad["net"],
                "same_net": (
                    v["net"] == pad["net"] if pad["net"] and v["net"] else None
                ),
                "hole": v["hole"],
                "outer": v["outer"],
                "distance_mil": dist,
                "hole_clearance_mil": dist - drill,
                "containment_mil": -dist - drill,
                "category": kind,
                "via_in_footprint": v.get("ref"),
                "via_mask": v["mask"],
                "paste_expansion": _mask(pad),
                "independent_opening": key in apertures,
            }
            if key in apertures:
                q = apertures[key]
                d = q.distance(pt) if not q.contains(pt) else -q.boundary.distance(pt)
                candidate.update(
                    opening_clearance_mil=d - drill,
                    opening_intersection=(
                        "inside"
                        if d - drill < -t
                        else "outside"
                        if d - drill > t
                        else "margin"
                    ),
                )
            rows.append(candidate)
    hits = [r for r in rows if r["category"] in HITS]

    def summary(values):
        return {k: len({r[k] for r in values}) for k in ("via", "pad", "ref")} | {
            "pairs": len(values)
        }

    groups = defaultdict(list)
    for r in rows:
        groups[r["category"]].append(r)
    with_hits = defaultdict(set)
    for r in hits:
        with_hits[r["via"]].add(r["layer"])
    return {
        "pcb_uuid": placed.uuid,
        "unit": "mil",
        "release": False,
        "step": layout.step,
        "uncertainty": t,
        "inputs": {
            "components": len(placed.components),
            "pads": len(placed.pads),
            "single_layer": len(keys),
            "multilayer": len(placed.pads) - len(keys),
            "vias": len(layout.drills),
            "embedded": sum("owner" in v for v in layout.drills.values()),
            "bounds": sorted(layout.bounds),
            "explicit_openings": sum(len(s) for s in layout.apertures.values()),
        },
        "missing_footprint_attributes": placed.absent_attributes,
        "via_precision": placed.precision,
        "contact": summary(hits),
        "both_sides": sum(len(x) == 2 for x in with_hits.values()),
        "different_named_nets": sum(r["same_net"] is False for r in hits),
        "categories": {k: summary(v) for k, v in sorted(groups.items())},
        "stencil_counts": dict(Counter(q["state"] for q in stk)),
        "stencil_overlap": sum(q.get("overlap", False) for q in stk),
        "unassigned_or_shared": ambiguities,
        "multilayer_apertures": multi,
        "unknown_single_layer_holes": sorted(k for k in keys if placed.pads[k]["hole"]),
        "stencil": sorted(stk, key=lambda x: x["id"]),
        "records": rows,
    }
