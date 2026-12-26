"""用稳定业务列比较两版表格。遇到重名或无法定位的行时不做位置配对。"""

from collections import Counter
from math import isfinite

from bench_compare import index
from bench_report import reason
from engineering import exact

TOTALS = {
    "G05.corner",
    "G06.stream",
    "G06.storage",
    "G06.buffer",
    "G07.scale",
    "G08.fit",
    "G09.measure",
    "G10.bounds",
    "G15.usage",
    "G17.span",
    "G18.rate",
    "G20.budget",
    "G20.scale",
}
PAIRS = {
    "T09",
    "G04.series",
    "G04.parallel",
    "G12.conflicts",
    "G18.repeat",
    "G22.gaps",
    "G22.split",
    "G24.conflicts",
    "G25.pairs",
}
TRIPLES = {"T08", "G04.best", "G16.reuse"}


def identity(key, columns):
    if key in TOTALS:
        return ()
    if key == "G26.plan":
        return (1,)
    if key == "T05":
        return (0, 2)
    if key in TRIPLES:
        return (0, 1, 2)
    if key in PAIRS or key in {"G23.burst", "G23.budget"} and columns[0] == "窗口μs":
        return (0, 1)
    return (0,)


def records(key, table):
    if table is None:
        return []
    columns = table["columns"].split()
    keys = identity(key, columns)
    result = []
    for pos, row in enumerate(table["rows"], 1):
        if key == "T04":
            keys = (0, 1) if row[2] is None else (0,)
        ident = tuple((columns[i], row[i]) for i in keys)
        result.append(
            (ident, pos, dict(zip(columns, row, strict=True)), reason(key, row))
        )
    return result


def diff_cell(a, b):
    after = {}
    for k in sorted(a.keys() | b.keys()):
        x, y = a.get(k), b.get(k)
        if k in a and k in b and x == y:
            continue
        item = {**({"before": x} if k in a else {}), **({"after": y} if k in b else {})}
        if type(x) in (int, float) and type(y) in (int, float):
            try:
                delta = float(exact(y) - exact(x))
                if isfinite(delta):
                    item["delta"] = delta
            except OverflowError:
                pass
        after[k] = item
    return after


def changes(current, previous):
    new, old = index(current), index(previous)
    counts = dict.fromkeys(
        ("same", "changed", "added", "missing", "ambiguous", "omitted"), 0
    )
    attention = dict.fromkeys(
        ("new", "persistent", "cleared", "unmatched_current", "unmatched_previous"), 0
    )
    items = []
    for key in sorted(old.keys() | new.keys()):
        prior = records(key, old.get(key))
        now = records(key, new.get(key))
        seen = Counter(r[0] for r in now)
        past = Counter(r[0] for r in prior)
        lookup = {r[0]: r for r in prior}
        for ident, pos, data, why in now:
            before = lookup.get(ident)
            if max(seen[ident], past[ident]) > 1:
                status = "ambiguous"
                before = None
            elif before is None:
                status = "added"
            else:
                status = "same" if data == before[2] and why == before[3] else "changed"
            counts[status] += 1
            if before:
                if why:
                    attention["persistent" if before[3] else "new"] += 1
                elif before[3]:
                    attention["cleared"] += 1
            elif why:
                attention["unmatched_current"] += 1
            if status == "same":
                continue
            item = {
                "action": key,
                "key": dict(ident),
                "status": status,
                "row": pos,
                "attention": why,
            }
            if before:
                item.update(
                    previous_row=before[1],
                    previous_attention=before[3],
                    cells=diff_cell(before[2], data),
                )
            else:
                item["values"] = data
            items.append(item)
        for ident, pos, data, why in prior:
            if seen[ident] == 1 and past[ident] == 1:
                continue
            status = (
                "omitted"
                if key not in new
                else "ambiguous"
                if seen[ident] or past[ident] > 1
                else "missing"
            )
            counts[status] += 1
            if why:
                attention["unmatched_previous"] += 1
            items.append(
                {
                    "action": key,
                    "key": dict(ident),
                    "status": status,
                    "previous_row": pos,
                    "previous_attention": why,
                    "previous_values": data,
                }
            )
    return {"counts": counts, "attention": attention, "items": items}
