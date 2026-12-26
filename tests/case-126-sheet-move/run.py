import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sheet_move_review import translation


def raw(d, stale=False, bad=False, rev=False):
    seg = [(120 + d, 40), (130 + d + int(bad), 40)]
    if rev:
        seg.reverse()
    data = [
        ("DOCHEAD", None, {"uuid": "p", "docType": "SCH_PAGE"}),
        ("COMPONENT", "part", {"x": 120 + d, "y": 40, "partId": "A.1"}),
        ("WIRE", "wire", {}),
        (
            "LINE",
            "seg",
            {
                "lineGroup": "wire",
                "startX": seg[0][0],
                "startY": 40,
                "endX": seg[1][0],
                "endY": 40,
            },
        ),
        (
            "ATTR",
            "tag",
            {
                "parentId": "wire",
                "value": "S",
                "key": "NET",
                "x": 130 if stale else 130 + d,
                "y": 40,
                "valueVisible": True,
            },
        ),
    ]
    return "|\n".join(
        json.dumps({"type": k, "id": i}) + "||" + json.dumps(v) for k, i, v in data
    )


net = {"A": {"1": "S"}}


def compare(test, after=net):
    return translation(
        raw(0), test, ["part", "wire"], (-100, 0), (0, 0, 100, 100), net, after
    )


assert compare(raw(-100, rev=True))["passed"]
assert not compare(raw(-100, stale=True))["passed"]
assert not compare(raw(-100, bad=True))["passed"]
assert not compare(raw(-100), {"A": {"1": "s"}})["passed"]
print(json.dumps({"passed": True, "negatives": 3, "reversed": True}))
