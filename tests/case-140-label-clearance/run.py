import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from label_review import screen_labels


def source(visible=True):
    rows = [
        ("DOCHEAD", None, {"docType": "SCH_PAGE", "uuid": "pg"}),
        ("COMPONENT", "p", {}),
        (
            "ATTR",
            "first",
            {"parentId": "p", "key": "Name", "value": "X", "valueVisible": visible},
        ),
        (
            "ATTR",
            "second",
            {"parentId": "p", "key": "Designator", "value": "J1", "valueVisible": True},
        ),
        (
            "ATTR",
            "empty",
            {"parentId": "p", "key": "NET", "value": "", "valueVisible": True},
        ),
        (
            "LINE",
            "diagonal",
            {"startX": 0, "startY": 0, "endX": 10, "endY": -10, "lineGroup": "D"},
        ),
        (
            "LINE",
            "wire",
            {"startX": 2, "startY": -9, "endX": 5, "endY": -9, "lineGroup": "H"},
        ),
    ]
    return "\n".join(
        json.dumps({"type": k, "id": i}) + "||" + json.dumps(q) + "|"
        for k, i, q in rows
    )


data = source()
boxes = {
    "first": [1, 8, 3, 10],
    "second": [2, 8, 4, 10],
    "empty": [0, 0, 0, 0],
    "p": [1, 3, 4, 5],
}


def run(raw=data, t=("first", "second"), b=boxes, margin=0, pg="pg"):
    return screen_labels(raw, uuid=pg, targets=list(t), boxes=b, margin=margin)


result = run()
hits = result["candidates"]
assert len(hits) == 3 and sum(z["kind"] == "ATTR" for z in hits) == 1
assert [h["other"] for h in hits].count("wire") == 2
assert not any(h["other"] == "diagonal" for h in hits)
assert result["empty_neighbors"] == ["empty"] and not result["release"]
fixed = {**boxes, "first": [1, 11, 3, 13], "second": [4, 11, 8, 13]}
assert not run(b=fixed)["candidates"]
assert sorted(r["other"] for r in run(b=fixed, margin=2)["candidates"]) == [
    "diagonal",
    "wire",
    "wire",
]
assert any(
    h["kind"] == "COMPONENT"
    for h in run(b={**boxes, "first": [1, 3, 3, 5]})["candidates"]
)
assert any(
    h["other"] == "diagonal"
    for h in run(b={**boxes, "first": [3, 3, 5, 5]})["candidates"]
)
blocked = 0
for task in [
    lambda: run(raw=source(False)),
    lambda: run(pg="q"),
    lambda: run(t=[]),
    lambda: run(t=["first", "first"]),
    lambda: run(margin=-1),
    lambda: run(b={**boxes, "p": [0] * 4}),
    lambda: run(b={**boxes, "first": [0] * 4}),
    lambda: run(b={**boxes, "foreign": [0, 1, 2, 3]}),
    lambda: run(b={k: v for k, v in boxes.items() if k != "p"}),
    lambda: run(b={**boxes, "p": [1, 2, float("inf"), 6]}),
    lambda: run(t=["empty"]),
]:
    try:
        task()
    except ValueError:
        blocked += 1
    else:
        raise AssertionError("无效输入未被拒绝")
print(
    json.dumps(
        {
            "passed": True,
            "overlap": len(hits),
            "after": 0,
            "blocked": blocked,
            "release": False,
        }
    )
)
