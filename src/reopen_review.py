"""同一原图两份独立副本的保存、关闭、复开差异检验。只读 CLI 输出。"""

import json
from collections import Counter

from native_checks import name, number, require, signature
from sheet_move_review import sheet


def _metadata(source):
    try:
        value = json.loads(source)
    except (TypeError, ValueError):
        return False
    return value == {"name": "", "uuid": "", "source": ""}


def _changes(prior, opened, frame):
    require(prior.keys() == opened.keys(), "复开后图元增减")
    changes = {}
    for uid, (kind, row) in prior.items():
        if uid is None:
            continue
        nxt, final = opened[uid]
        require(kind == nxt and row.keys() == final.keys(), "复开后字段或对象类型变化")
        for field, before in row.items():
            value = final[field]
            if before == value and (
                not isinstance(value, bool) or type(before) is type(value)
            ):
                continue
            label = None
            if (
                kind == "ATTR"
                and field == "x"
                and frame
                and row.get("parentId") == frame
                and row.get("key") in ("Border", "Title Block")
                and row.get("value") == "1"
            ):
                number(value, field)
                number(before, field)
                label = row["key"]
            elif (
                kind == "ATTR"
                and field in ("x", "y")
                and abs(number(value, field) - number(before, field)) <= 1e-8
            ):
                label = "coordinate_precision"
            elif (
                kind == "COMPONENT"
                and field == "attrs"
                and isinstance(before, dict)
                and isinstance(value, dict)
                and _metadata(before.get("FootprintName"))
                and value == {**before, "FootprintName": None}
            ):
                label = "empty_footprint_name"
            require(label is not None, "复开产生未解释的变更 " + uid + " / " + field)
            changes[uid, field] = (label, before, value)
    return changes


def check_reopened(control, saved, control_reopened, saved_reopened, *, frame=None):
    """control 与 saved 分别是原样保存和按计划保存的内存回读。复开结果必须来自相应副本。"""
    parsed = [sheet(s) for s in (control, saved, control_reopened, saved_reopened)]
    require(len({i[0] for i in parsed}) == 1, "复核输入不是同一页")
    a, b, c, d = [i[1] for i in parsed]
    require(all(None in item for item in (a, b, c, d)), "图页头异常")
    if frame:
        name(frame, "图框图元 ID")
        for item in (a, b, c, d):
            require(frame in item and item[frame][0] == "COMPONENT", "图框缺失")
    reference = _changes(a, c, frame)
    observed = _changes(b, d, frame)
    require(reference == observed, "保存后的变化与对照工程不一致")
    related = [
        (kind, old, new)
        for (kind, old, new) in observed.values()
        if kind in ("Border", "Title Block")
    ]
    if related:
        require(
            sorted(z[0] for z in related) == ["Border", "Title Block"]
            and len({z[2] - z[1] for z in related}) == 1,
            "图框与标题栏偏移不一致",
        )
        for (uid, k), (kind, _, _) in observed.items():
            if kind in ("Border", "Title Block"):
                require(
                    a[uid] == b[uid] and c[uid] == d[uid],
                    "图框属性必须与独立样本逐项相同",
                )
    return {
        "page": parsed[0][0],
        "counts": dict(Counter(v[0] for v in observed.values())),
        "observed": [
            {
                "id": uid,
                "field": key,
                "kind": label,
                "before": first if key != "attrs" else first["FootprintName"],
                "after": last if key != "attrs" else None,
            }
            for (uid, key), (label, first, last) in sorted(observed.items())
        ],
        "source_hashes": [
            signature(s) for s in (control, saved, control_reopened, saved_reopened)
        ],
        "resave_matches_control": True,
        "release": False,
    }
