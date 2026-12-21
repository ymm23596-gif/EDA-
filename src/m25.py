"""批次测试记录与一次通过率。"""

from engineering import (
    fields,
    ident,
    integer,
    interval,
    num,
    outcome,
    require,
    seq,
    unique,
)


def check(data):
    fields(data, "expected limits records")
    units = unique(data["expected"])
    require(
        isinstance(data["limits"], dict) and 0 < len(data["limits"]) <= 256,
        "项目限值缺失",
    )
    limits = {ident(k): interval(v, -1e15) for k, v in data["limits"].items()}
    history = {k: {} for k in units}
    for row in seq(data["records"], 4096) if data["records"] != [] else []:
        fields(row, "serial attempt values")
        serial = ident(row["serial"])
        n = integer(row["attempt"], 1, 4096)
        require(serial in history and n not in history[serial], "意外序列号或重复记录")
        readings = row["values"]
        require(
            isinstance(readings, dict) and readings.keys() <= limits.keys(),
            "未知测试项目",
        )
        failed = {}
        for k, (lo, hi) in limits.items():
            if k not in readings:
                failed[k] = "缺失"
            elif not lo <= num(readings[k], -1e15) <= hi:
                failed[k] = "越界"
        history[serial][n] = failed
    issues = []
    first = final = 0
    untested = []
    recovered = []
    remaining = []
    failures = {
        k: {"missing": 0, "out_of_range": 0, "affected_units": 0} for k in limits
    }
    for serial, attempts in history.items():
        if not attempts:
            untested.append(serial)
            issues.append(serial + " 未测")
            continue
        require(max(attempts) == len(attempts), "缺少前次测试记录")
        first += not attempts[1]
        final += not attempts[len(attempts)]
        affected = set()
        for errors in attempts.values():
            for test, reason in errors.items():
                affected.add(test)
                failures[test]["missing" if reason == "缺失" else "out_of_range"] += 1
        for test in affected:
            failures[test]["affected_units"] += 1
        if attempts[len(attempts)]:
            remaining.append(serial)
        elif affected:
            recovered.append(serial)
        if any(attempts.values()):
            issues.append(serial + " 测试异常待复核")
    return outcome(
        {
            "untested": untested,
            "recovered": recovered,
            "remaining": remaining,
            "by_test": failures,
            "tested_pct": (len(units) - len(untested)) * 100 / len(units),
            "first_pass_pct": first * 100 / len(units),
            "final_pass_pct": final * 100 / len(units),
            "attempts": {k: [a[n] for n in sorted(a)] for k, a in history.items()},
        },
        issues,
    )
