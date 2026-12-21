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
    for row in seq(data["records"], 4096):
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
    for serial, attempts in history.items():
        if not attempts:
            issues.append(serial + " 未测")
            continue
        require(max(attempts) == len(attempts), "缺少前次测试记录")
        first += not attempts[1]
        final += not attempts[len(attempts)]
        if any(attempts.values()):
            issues.append(serial + " 测试异常待复核")
    return outcome(
        {
            "first_pass_pct": first * 100 / len(units),
            "final_pass_pct": final * 100 / len(units),
            "attempts": {k: [a[n] for n in sorted(a)] for k, a in history.items()},
        },
        issues,
    )
