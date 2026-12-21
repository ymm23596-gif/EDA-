"""差分总线端接拓扑。"""

from engineering import exact, fields, ident, interval, num, outcome, pos, require, seq


def check(data):
    fields(data, "allowed_ohm stub_max_mm nodes")
    lo, hi = interval(data["allowed_ohm"], 1e-15)
    limit = num(data["stub_max_mm"])
    names = set()
    positions = {}
    issues = []
    g = 0
    for node in seq(data["nodes"]):
        fields(node, "name position_mm stub_mm ohm")
        name = ident(node["name"])
        position = num(node["position_mm"])
        require(name not in names and position not in positions, "节点位置或名称重复")
        names.add(name)
        positions[position] = node
        if num(node["stub_mm"]) > limit:
            issues.append(name + " 支线超长")
        if node["ohm"] is not None:
            g += 1 / exact(pos(node["ohm"]))
    require(len(names) >= 2, "至少两个节点")
    ends = [min(positions), max(positions)]
    for p, node in positions.items():
        r = node["ohm"]
        if p in ends and (r is None or not lo <= r <= hi):
            issues.append(node["name"] + " 端接缺失或不匹配")
        if p not in ends and r is not None:
            issues.append(node["name"] + " 中间节点多装端接")
    return outcome(
        {
            "endpoints": [positions[p]["name"] for p in ends],
            "equivalent_ohm": float(1 / g) if g else None,
        },
        issues,
    )
