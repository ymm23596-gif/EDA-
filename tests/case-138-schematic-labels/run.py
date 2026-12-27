import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

from label_review import label_delta, review_labels


def raw(uuid, items):
    rows = [("DOCHEAD", None, {"docType": "SCH_PAGE", "uuid": uuid}), *items]
    return "\n".join(
        json.dumps({"type": k, "id": i}) + "||" + json.dumps(r) + "|"
        for k, i, r in rows
    )


comp = {"x": 90, "y": -10, "partId": "X", "rotation": 0}
label = {
    "parentId": "part",
    "key": "Designator",
    "value": "U1",
    "x": 80,
    "y": -30,
    "valueVisible": True,
    "align": "LEFT_BOTTOM",
}
items = [
    ("COMPONENT", "part", comp),
    ("ATTR", "desc", label),
    ("ATTR", "note", {**label, "value": "A", "key": "Name"}),
]
a = raw("pg", items)
b = raw("b", [])
t = deepcopy(items)
for _, _, r in t:
    r["x"] += 22
t[2][2]["value"] = "B"
kept = raw("pg", t)
ok = review_labels([(b, b), (a, kept)], ["pg", "b"])
assert (
    ok["pages"][0]["moved_with_owner"] == 2
    and ok["pending"] == 0
    and ok["expressions"] == 1
    and not ok["release"]
)
t[2][2].update(x=92, rotation=90, align=None)
t[1][2]["valueVisible"] = False
changed = raw("pg", t)
found = label_delta(a, changed)
assert found["issues"] == {"删除或隐藏": 1, "相对位移": 1, "角度": 1, "对齐": 1}
assert found["changes"][1]["drift"] == [-10, 0] and found["changes"][1]["ref"] == "U1"
assert label_delta(changed, a)["issues"]["新增或显现"] == 1
assert (
    len(
        label_delta(
            a, raw("pg", [("COMPONENT", "part", {**comp, "rotation": 90}), *items[1:]])
        )["changes"]
    )
    == 2
)


def with_change(**values):
    return raw("pg", [*items[:2], ("ATTR", "note", {**items[2][2], **values})])


rejected = 0
for fn in [
    lambda: label_delta(a, b),
    lambda: label_delta(a, with_change(key="Value")),
    lambda: label_delta(a, with_change(x="30")),
    lambda: label_delta(a, with_change(valueVisible="false")),
    lambda: label_delta(a, with_change(rotation=float("nan"))),
    lambda: label_delta(a, raw("pg", items + [("ATTR", "rep", label)])),
    lambda: review_labels([(a, a)], ["pg", "b"]),
    lambda: review_labels([(a, a), (a, a)], ["pg", "b"]),
    lambda: review_labels([(a, a)], ["pg", "pg"]),
    lambda: review_labels([], []),
]:
    try:
        fn()
    except ValueError:
        rejected += 1
    else:
        raise AssertionError("未拒绝不完整或不一致的回读")
print(
    json.dumps(
        {
            "passed": True,
            "blocked": rejected,
            "kept": 2,
            "review": len(found["changes"]),
            "release": False,
        }
    )
)
