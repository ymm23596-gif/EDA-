"""差分总线端接拓扑。"""

from engineering import exact, fields, ident, interval, num, outcome, pos, require, seq


def check(data):
    fields(data, "allowed_ohm stub_max_mm nodes", "load_ohm")
    lo, hi = interval(data["allowed_ohm"], 1e-15)
    limit = num(data["stub_max_mm"])
    names = set()
    positions = {}
    issues = []
    g = 0
    g_low = g_high = 0
    for node in seq(data["nodes"]):
        fields(node, "name position_mm stub_mm ohm", "tolerance_pct")
        name = ident(node["name"])
        position = num(node["position_mm"])
        require(name not in names and position not in positions, "节点位置或名称重复")
        names.add(name)
        positions[position] = node
        if num(node["stub_mm"]) > limit:
            issues.append(name + " 支线超长")
        if node["ohm"] is not None:
            resistance = exact(pos(node["ohm"]))
            tol = exact(num(node.get("tolerance_pct", 0), 0, 99.99)) / 100
            rmin, rmax = resistance * (1 - tol), resistance * (1 + tol)
            g += 1 / resistance
            g_low += 1 / rmax
            g_high += 1 / rmin
            if lo <= node["ohm"] <= hi and (rmin < exact(lo) or rmax > exact(hi)):
                issues.append(name + " 端接容差越界")
        else:
            require("tolerance_pct" not in node, "未装端接不能填容差")
    require(len(names) >= 2, "至少两个节点")
    ends = [min(positions), max(positions)]
    for p, node in positions.items():
        r = node["ohm"]
        if p in ends and (r is None or not lo <= r <= hi):
            issues.append(node["name"] + " 端接缺失或不匹配")
        if p not in ends and r is not None:
            issues.append(node["name"] + " 中间节点多装端接")
    if "load_ohm" in data:
        a, b = map(exact, interval(data["load_ohm"], 1e-15))
        if not g or 1 / g_high < a or 1 / g_low > b:
            issues.append("总端接阻值区间不符")
    return outcome(
        {
            "load_range_ohm": [float(1 / g_high), float(1 / g_low)] if g else None,
            "endpoints": [positions[p]["name"] for p in ends],
            "equivalent_ohm": float(1 / g) if g else None,
        },
        issues,
    )
