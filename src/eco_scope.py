"""对照工程变更单检查 PCB 变化范围。重铺结果与覆铜定义分开报告。"""

from collections import Counter

import native_checks as nc


def boundaries(rows):
    """仅从官方文档接口的记录提取。保留重复边界、连接设置和优先级。"""
    owners = Counter()
    for kind, _, item in rows:
        if kind == "POUR":
            nc.require(
                type(item.get("layerId")) is int
                and isinstance(item.get("netName"), str)
                and item.get("path"),
                "覆铜边界信息不足",
            )
            owners[nc.signature(item)] += 1
    return owners


def review(before, after, old, new, *, moved, models, tracks):
    """参数是两份 pcb_readback、两份 boundaries、精确预期的位号与网络集合。"""
    diff = nc.board_delta(before, after)
    blocked = set(diff) - {"anchors", "models", "routes"}
    for k, expected in (("anchors", moved), ("models", models)):
        if {x["ref"] for x in diff.get(k, [])} != set(expected):
            blocked.add(k)
    lines, fills = [], []
    for change in diff.get("routes", []):
        net = change["net"]
        for kind in change["changed"]:
            if kind == "lines":
                lines.append(net)
            elif kind == "planes":
                fills.append(net)
            else:
                blocked.add(kind)
    if set(lines) != set(tracks):
        blocked.add("lines")
    if old != new:
        blocked.add("boundaries")
    for board, owners in ((before, old), (after, new)):
        if sum(owners.values()) != len(board["planes"]) or any(
            not p[2] for p in board["planes"]
        ):
            blocked.add("planes")
        for issue in ("unfilled", "orphan_fills"):
            if board["issues"][issue]:
                blocked.add(issue)
    if before["issues"] != after["issues"]:
        blocked.add("issues")
    return {
        "unexpected": sorted(blocked),
        "line_nets": lines,
        "fill_review": fills,
        "boundaries_removed": sum((old - new).values()),
        "boundaries_added": sum((new - old).values()),
        "release": False,
    }
