"""按原网名建立索引，显式跨接才连边，保留 NC。"""

from collections import defaultdict, deque

from engineering import fields, ident, require, seq, unique
from m27 import groups


def route(pins, links, ends):
    """节点为网络，边为用户确认的双向跨接。按最少跨接次数广度优先。"""

    def get(pin):
        require(pins.get(ident(pin)) is not None, "未知端点或 NC " + pin)
        return pins[pin]

    require(len(seq(ends, 2)) == 2, "需要起点和终点")
    start, target = map(get, ends)
    graph = defaultdict(list)
    seen = set()
    for pair in seq(links, 4096) if links != [] else []:
        require(len(seq(pair, 2)) == 2, "跨接必须为一对端点")
        a, b = pair
        left, right = get(a), get(b)
        edge = frozenset(pair)
        require(a != b and edge not in seen, "重复或自连的跨接")
        seen.add(edge)
        graph[left].append((right, a, b))
        graph[right].append((left, b, a))
    parent = {start: None}
    queue = deque([start])
    while queue and target not in parent:
        here = queue.popleft()
        for there, a, b in sorted(graph[here]):
            if there not in parent:
                parent[there] = (here, a, b)
                queue.append(there)
    hops = []
    current = target
    while parent.get(current):
        previous, a, b = parent[current]
        hops.append({"from": previous, "via": [a, b], "to": current})
        current = previous
    return {
        "ends": ends,
        "net_pair": [start, target],
        "found": target in parent,
        "hops": hops[::-1],
    }


def trace(data, selected):
    fields(data, "pins", "query links ends required accessible")
    pins = data["pins"]
    require(isinstance(pins, dict) and pins, "需要非空逐脚网表")
    nets = groups(pins) if any(v is not None for v in pins.values()) else {}
    by_ref = defaultdict(list)
    for pin in pins:
        ref, sep, number = ident(pin).rpartition(".")
        require(sep and ident(ref) and ident(number), "端点应为 位号.脚号")
        by_ref[ref].append(pin)
    out = {}
    if "T04" in selected:
        q = data.get("query")
        require(isinstance(q, dict) and len(q) == 1, "指定一个 pin、ref 或 net 查询")
        kind, value = next(iter(q.items()))
        ident(value)
        if kind == "ref":
            hits = by_ref.get(value, [])
        elif kind == "pin":
            hits = [value] if value in pins else []
        else:
            require(kind == "net", "查询类型未知")
            hits = nets.get(value, [])
        require(hits, "未找到 " + value)
        names = sorted({pins[p] for p in hits if pins[p] is not None})
        out["T04"] = {
            "matches": {p: pins[p] for p in sorted(hits)},
            "members": {k: sorted(nets[k]) for k in names},
        }
    if "T05" in selected:
        out["T05"] = route(pins, data.get("links", []), data.get("ends"))
    if "T06" in selected:
        required = unique(data.get("required"))
        points = data.get("accessible")
        access = defaultdict(list)
        for p in unique(points, 4096) if points != [] else []:
            require(pins.get(p) is not None, "测点未知或 NC " + p)
            access[pins[p]].append(p)
        missing = [k for k in required if k not in nets]
        blind = [k for k in required if k in nets and not access[k]]
        out["T06"] = {
            "unknown_nets": missing,
            "inaccessible": blind,
            "points": {k: sorted(access[k]) for k in required},
            "covered": len(required) - len(missing) - len(blind),
            "total": len(required),
        }
    return out
