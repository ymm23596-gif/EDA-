"""只比较同板覆铜重建前后的边界与填充。输入为官方客户端的两次 PCB 文档流。"""

from collections import Counter

from native_checks import compound, name, number, records, require, signature

# 针对 API 的原始坐标及角度。仅容忍数值末尾噪声，不接受人为放大的容差。
EPSILON = 1e-9


def _parse(source):
    owners, fills, region_ids = {}, {}, set()
    board = None
    for kind, uid, row in records(source):
        if kind == "DOCHEAD":
            require(board is None, "PCB 文档头重复")
            board = name(row.get("uuid"), "板标识")
        elif kind == "POUR":
            name(uid, "覆铜 ID")
            number(row.get("layerId"), "覆铜层")
            name(row.get("netName"), "覆铜所属网络")
            require(isinstance(row.get("path"), list) and row["path"], "覆铜边界缺失")
            owners[uid] = row
        elif kind == "POURED":
            [parent] = compound(uid, kind, 2)
            name(parent, "覆铜边界 ID")
            zones = row.get("pourFill")
            require(
                parent not in fills and isinstance(zones, list) and zones,
                "填充区缺失或重复",
            )
            for zone in zones:
                require(
                    isinstance(zone, dict) and type(zone.get("fill")) is bool,
                    "填充类型错误",
                )
                require(
                    isinstance(zone.get("path"), list) and zone["path"], "填充轮廓缺失"
                )
                key = name(zone.get("id"), "填充区实例 ID")
                require(key not in region_ids, "填充区标识重复")
                region_ids.add(key)
                require(
                    number(zone.get("strokeWidth"), "填充宽度") >= 0, "填充宽度错误"
                )
            require(any(z["fill"] for z in zones), "没有有效填充")
            fills[parent] = row
    require(owners and owners.keys() == fills.keys(), "覆铜与填充没有一一对应")
    return board, owners, fills, region_ids


def _contour(path):
    require(isinstance(path, list) and len(path) >= 5, "填充轮廓缺少起点或线段")
    yield "x", number(path[0], "起点 X")
    yield "y", number(path[1], "起点 Y")
    index = 2
    while index < len(path):
        token = path[index]
        if isinstance(token, str):
            require(token in ("ARC", "L"), "不支持的填充轮廓指令")
            yield token, 0
            index += 1
            if token == "ARC":
                require(index < len(path), "缺少圆弧角度")
                yield "angle", number(path[index], "圆弧角度")
                index += 1
        require(index + 1 < len(path), "填充轮廓坐标不完整")
        yield "x", number(path[index], "X")
        yield "y", number(path[index + 1], "Y")
        index += 2


def _meta(value, ignored):
    return signature({k: v for k, v in value.items() if k not in ignored})


def audit_pour_rebuild(before, after):
    """次序不符也交人工核对，不把重排、增删或无法解析的路径当作浮点变化。"""
    origin, owners, left, ids = _parse(before)
    board, bounds, right, new_ids = _parse(after)
    require(origin == board, "比较的 PCB 不同")
    require(signature(owners) == signature(bounds), "覆铜边界、网络、层或规则发生变化")
    contours, changed, renewed = 0, 0, 0
    max_xy, max_angle = 0.0, 0.0
    by_layer = Counter()
    for owner, a in left.items():
        b = right[owner]
        require(_meta(a, {"pourFill"}) == _meta(b, {"pourFill"}), "覆铜属性发生变化")
        by_layer[str(owners[owner]["layerId"])] += 1
        require(len(a["pourFill"]) == len(b["pourFill"]), "填充区数量变化")
        for x, y in zip(a["pourFill"], b["pourFill"], strict=True):
            require(
                _meta(x, {"id", "path"}) == _meta(y, {"id", "path"}), "填充区属性变化"
            )
            renewed += x["id"] != y["id"]
            require(
                x["id"] == y["id"] or y["id"] not in ids, "填充区标识被另一对象复用"
            )
            require(len(x["path"]) == len(y["path"]), "挖空或轮廓数量变化")
            for p, q in zip(x["path"], y["path"], strict=True):
                contours += 1
                delta = False
                for (i, u), (j, v) in zip(_contour(p), _contour(q), strict=True):
                    require(i == j, "填充指令次序变化")
                    diff = abs(u - v)
                    require(
                        diff <= EPSILON, f"覆铜 {owner} 轮廓 {contours} 的 {i} 发生变化"
                    )
                    if diff:
                        delta = True
                    if i == "angle":
                        max_angle = max(max_angle, diff)
                    else:
                        max_xy = max(max_xy, diff)
                changed += delta
    return {
        "regions": len(owners),
        "zones": len(new_ids),
        "new_ids": renewed,
        "contours": contours,
        "numeric_changes": changed,
        "max_coordinate_delta": max_xy,
        "max_angle_delta": max_angle,
        "by_layer": dict(sorted(by_layer.items())),
        "absolute_limit": EPSILON,
        "release": False,
        "scope": "仅复核两次读回的覆铜及填充路径。未检查其他图元、导通、回流或加工能力。",
    }
