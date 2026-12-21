"""上电时序窗口与死锁分析。"""

from engineering import fields, ident, interval, num, outcome, require, unique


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
            num(spec["deadline_ms"]),
        )
    times = {}
    issues = []
    while pending:
        ready = sorted(
            k for k, (deps, _, _) in pending.items() if set(deps) <= times.keys()
        )
        if not ready:
            issues.append("存在循环，以下节点无法启动 " + ",".join(sorted(pending)))
            break
        for k in ready:
            deps, (low, high), deadline = pending.pop(k)
            early = max((times[p]["earliest_ms"] for p in deps), default=0) + low
            late = max((times[p]["latest_ms"] for p in deps), default=0) + high
            times[k] = {
                "earliest_ms": early,
                "latest_ms": late,
                "margin_ms": deadline - late,
            }
            if late > deadline:
                issues.append(k + " 最晚启动超时")
    return outcome({"timing": times, "blocked": sorted(pending)}, issues)
