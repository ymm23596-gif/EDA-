"""按稳定子项编号对照结果，区分未运行与输出变化。"""

from bench_report import reason, tables


def index(report):
    from workbench import LEGACY_NAMES, ORIGINAL

    result = {}
    for code, data in report["results"].items():
        key = code.split(".")[0]
        for action, title, columns, rows in tables(code, data):
            if code in ORIGINAL:
                value = data[action]
            elif code in LEGACY_NAMES:
                value = data
            else:
                value = data[action.split(".")[1]]
            result[action] = {
                "source": key,
                "title": title,
                "columns": columns,
                "rows": rows,
                "raw": value,
                "review": sum(bool(reason(action, r)) for r in rows),
            }
    return result


def compare(current, previous):
    old = index(previous)
    new = index(current)
    changes = {}
    counts = dict.fromkeys(("added", "changed", "same", "omitted"), 0)
    for k in sorted(old.keys() | new.keys()):
        a, b = old.get(k), new.get(k)
        if not b:
            status = "omitted"
        elif not a:
            status = "added"
        elif a["raw"] == b["raw"]:
            status = "same"
        else:
            status = "changed"
        counts[status] += 1
        changes[k] = {
            "status": status,
            "previous_rows": len(a["rows"]) if a else None,
            "current_rows": len(b["rows"]) if b else None,
            "previous_attention": a["review"] if a else None,
            "current_attention": b["review"] if b else None,
        }
    return {
        "baseline_revision": previous["revision"],
        "baseline_sha256": previous["input_sha256"],
        "counts": counts,
        "actions": changes,
    }


def summary(report):
    result = {k: report[k] for k in ("revision", "input_sha256")}
    rows = index(report)
    result["tables"] = len(rows)
    result["rows"] = sum(len(v["rows"]) for v in rows.values())
    result["attention"] = sum(v["review"] for v in rows.values())
    result["by_action"] = {k: v["review"] for k, v in rows.items() if v["review"]}
    return result
