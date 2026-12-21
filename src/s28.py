"""插件孔配合与最小残环。"""

from engineering import exact, fields, ident, num, outcome, pos, require, seq


def check(data):
    fields(data, "pins clearance_mm ring_mm")
    gap = exact(num(data["clearance_mm"]))
    ring = exact(pos(data["ring_mm"]))
    results = {}
    margins = []
    issues = []
    for pin in seq(data["pins"]):
        fields(
            pin,
            "id pin_max_mm finished_min_mm drill_max_mm pad_min_mm offset_mm",
            "pin_offset_mm",
        )
        name = ident(pin["id"])
        require(name not in results, "重复引脚")
        import math

        dim = pin["pin_max_mm"]
        if isinstance(dim, list):
            require(len(dim) == 2, "矩形引脚需要宽厚两项")
            square = sum(exact(pos(d)) ** 2 for d in dim)
            metal = exact(math.sqrt(float(square)))
        else:
            metal = exact(pos(dim))
            square = metal**2
        offset = exact(num(pin.get("pin_offset_mm", 0)))
        hole = exact(pos(pin["finished_min_mm"]))
        drill = exact(pos(pin["drill_max_mm"]))
        require(drill >= hole, "生产钻径小于成品孔下限")
        clearance = hole - metal - 2 * offset
        residual = (exact(pos(pin["pad_min_mm"])) - drill) / 2 - exact(
            num(pin["offset_mm"])
        )
        results[name] = {
            "required_pad_mm": float(drill + 2 * (ring + exact(pin["offset_mm"]))),
            "required_finished_mm": float(metal + 2 * offset + gap),
            "clearance_mm": float(clearance),
            "ring_mm": float(residual),
        }
        margins.extend((clearance - gap, residual - ring))
        room = hole - gap - 2 * offset
        if room < 0 or room**2 < square:
            issues.append(name + " 装配间隙不足")
        if residual < ring:
            issues.append(name + " 最小残环不足")
    return outcome({"pins": results, "min_margin_mm": float(min(margins))}, issues)
