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
        fields(pin, "id pin_max_mm finished_min_mm drill_max_mm pad_min_mm offset_mm")
        name = ident(pin["id"])
        require(name not in results, "重复引脚")
        metal = exact(pos(pin["pin_max_mm"]))
        hole = exact(pos(pin["finished_min_mm"]))
        drill = exact(pos(pin["drill_max_mm"]))
        require(drill >= hole, "生产钻径小于成品孔下限")
        clearance = hole - metal
        residual = (exact(pos(pin["pad_min_mm"])) - drill) / 2 - exact(
            num(pin["offset_mm"])
        )
        results[name] = {"clearance_mm": float(clearance), "ring_mm": float(residual)}
        margins.extend((clearance - gap, residual - ring))
        if clearance < gap:
            issues.append(name + " 装配间隙不足")
        if residual < ring:
            issues.append(name + " 最小残环不足")
    return outcome({"pins": results, "min_margin_mm": float(min(margins))}, issues)
