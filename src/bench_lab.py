"""台架记录只读分析。项目名称应含单位，同一批使用同一限值和工况。"""

import statistics
from itertools import pairwise

import m25
from engineering import exact, fields, num, require


def stats(history, limits, robust):
    latest = {k: v[-1] for k, v in history.items() if v}
    metrics = {}
    for key, (lo, hi) in limits.items():
        samples = {k: v[key] for k, v in latest.items() if key in v}
        values = list(samples.values())
        margins = {
            s: min(exact(v) - exact(lo), exact(hi) - exact(v))
            for s, v in samples.items()
        }
        worst = min(margins.values(), default=None)
        metrics[key] = {
            "count": len(values),
            "missing": len(history) - len(values),
            "min": min(values, default=None),
            "max": max(values, default=None),
            "mean": statistics.fmean(values) if values else None,
            "sample_sd": statistics.stdev(values) if len(values) > 1 else None,
            "min_margin": float(worst) if worst is not None else None,
            "worst_units": [s for s, m in margins.items() if m == worst],
        }
        if robust:
            median = statistics.median(values) if values else None
            metrics[key].update(
                median=median,
                mad=statistics.median(abs(x - median) for x in values)
                if values
                else None,
            )
    return metrics


def drift(history, limits, thresholds, basis):
    require(
        isinstance(thresholds, dict) and thresholds.keys() == limits.keys(),
        "每个测试项目都需要绝对漂移阈值",
    )
    bounds = {k: exact(num(v)) for k, v in thresholds.items()}
    rows = []
    insufficient = []
    for serial, attempts in history.items():
        if len(attempts) < 2:
            insufficient.append(serial)
            continue
        for i, (a, b) in enumerate(pairwise(attempts), 1):
            if basis == "initial":
                a = attempts[0]
            for key, bound in bounds.items():
                delta = exact(b[key]) - exact(a[key]) if key in a and key in b else None
                rows.append(
                    {
                        "serial": serial,
                        "test": key,
                        "attempts": [1 if basis == "initial" else i, i + 1],
                        "delta": float(delta) if delta is not None else None,
                        "limit": thresholds[key],
                        "status": "缺读数"
                        if delta is None
                        else "超限"
                        if abs(delta) > bound
                        else "范围内",
                    }
                )
    return {"unpaired": insufficient, "comparisons": rows}


def queue(history, limits):
    tasks = []
    for serial, attempts in history.items():
        for key, (lo, hi) in limits.items():
            missing = []
            outside = []
            for i, row in enumerate(attempts, 1):
                if key not in row:
                    missing.append(i)
                elif not lo <= row[key] <= hi:
                    outside.append(i)
            if not attempts:
                reason = "未测"
            elif len(attempts) in outside:
                reason = "超限复测"
            elif len(attempts) in missing:
                reason = "补测"
            elif outside or missing:
                reason = "恢复待复核"
            else:
                continue
            tasks.append(
                {
                    "serial": serial,
                    "test": key,
                    "reason": reason,
                    "last": attempts[-1].get(key) if attempts else None,
                    "limits": [lo, hi],
                    "missing": missing,
                    "outside": outside,
                }
            )
    rank = ["超限复测", "补测", "未测", "恢复待复核"]
    return sorted(
        tasks, key=lambda t: (rank.index(t["reason"]), t["test"], t["serial"])
    )


def lab(data, selected):
    fields(data, "m25", "thresholds robust drift_basis")
    basis = data.get("drift_basis", "previous")
    require(basis in ("previous", "initial"), "漂移基准须为 previous 或 initial")
    robust = data.get("robust", False)
    require(type(robust) is bool, "robust 必须为布尔值")
    batch = fields(data["m25"], "expected limits records")
    limits = batch["limits"]
    require(
        isinstance(limits, dict)
        and isinstance(batch["records"], list)
        and isinstance(batch["expected"], list),
        "M25 输入类型错误",
    )
    require(
        (len(batch["records"]) + len(batch["expected"])) * len(limits) <= 20000,
        "请分批提交，单批最多 20000 个读数及预期项",
    )
    # M25 验证项目、限值、序列号以及轮次连续性。异常读数仍需进入分析。
    m25.check(batch)
    history = {s: [] for s in batch["expected"]}
    for row in sorted(batch["records"], key=lambda r: r["attempt"]):
        history[row["serial"]].append(row["values"])
    out = {}
    if "T07" in selected:
        out["T07"] = stats(history, limits, robust)
    if "T08" in selected:
        out["T08"] = drift(history, limits, data.get("thresholds"), basis)
        if basis == "initial":
            out["T08"]["basis"] = basis
    if "T09" in selected:
        out["T09"] = {"tasks": queue(history, limits)}
    return out
