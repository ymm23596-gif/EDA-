"""上电时序窗口与死锁分析。"""

from engineering import exact, fields, ident, interval, num, outcome, require, unique


def cycle_groups(pending):
    """用互达关系区分死锁环和仅等待前级的节点，含自依赖。"""
    reachable = {}
    for node in pending:
        found = set()
        todo = list(pending[node][0])
        while todo:
            dep = todo.pop()
            if dep not in found and dep in pending:
                found.add(dep)
                todo.extend(pending[dep][0])
        reachable[node] = found
    groups = []
    done = set()
    for node in sorted(pending):
        if node in reachable[node] and node not in done:
            group = sorted(x for x in reachable[node] if node in reachable[x])
            done.update(group)
            groups.append(group)
    return groups, sorted(pending.keys() - done)


def check(data):
    rails = fields(data, "rails")["rails"]
    require(isinstance(rails, dict) and 0 < len(rails) <= 256, "缺少电源节点")
    pending = {}
    for name, spec in rails.items():
        fields(spec, "after delay_ms deadline_ms")
        deps = unique(spec["after"]) if spec["after"] != [] else []
        require(set(deps) <= rails.keys(), "依赖的电源节点不存在")
        pending[ident(name)] = (
            deps,
            interval(spec["delay_ms"]),
            exact(num(spec["deadline_ms"])),
        )
    times = {}
    bounds = {}
    paths = {}
    issues = []
    while pending:
        ready = sorted(
            k for k, (deps, _, _) in pending.items() if set(deps) <= times.keys()
        )
        if not ready:
            break
        for k in ready:
            deps, (low, high), deadline = pending.pop(k)
            early = max((bounds[p][0] for p in deps), default=0) + exact(low)
            slow = max(sorted(deps), key=lambda p: bounds[p][1], default=None)
            late = (bounds[slow][1] if slow else 0) + exact(high)
            bounds[k] = (early, late)
            paths[k] = paths.get(slow, []) + [k]
            times[k] = {
                "earliest_ms": float(early),
                "latest_ms": float(late),
                "margin_ms": float(deadline - late),
                "critical_path": paths[k],
            }
            if late > deadline:
                issues.append(k + " 最晚启动超时")
    groups, waiting = cycle_groups(pending)
    for group in groups:
        issues.append("启动循环 " + ",".join(group))
    if waiting:
        issues.append("受前级阻塞 " + ",".join(waiting))
    return outcome(
        {
            "timing": times,
            "blocked": sorted(pending),
            "cycles": groups,
            "waiting": waiting,
        },
        issues,
    )
