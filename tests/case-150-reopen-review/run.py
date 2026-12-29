import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from reopen_review import check_reopened


def source(x, meta, rounding, anchor=0, hidden=False, remove=False):
    envelope = {"name": "", "source": "", "uuid": ""}
    frame = {
        "attrs": {"FootprintName": json.dumps(envelope) if meta else None},
        "x": 0,
        "y": 0,
    }
    rows = [
        ("DOCHEAD", None, {"uuid": "p", "docType": "SCH_PAGE"}),
        ("COMPONENT", "sheet", frame),
        ("COMPONENT", "r", {"x": anchor, "y": 4}),
        (
            "ATTR",
            "br",
            {"parentId": "sheet", "x": x, "key": "Border", "value": "1", "y": 8},
        ),
        (
            "ATTR",
            "tb",
            {
                "parentId": "sheet",
                "x": x + (2 if hidden else 0),
                "key": "Title Block",
                "value": "1",
                "y": 12,
            },
        ),
        (
            "ATTR",
            "a",
            {"parentId": "r", "x": rounding, "y": -70, "key": "NET", "value": "S"},
        ),
    ]
    return "|\n".join(
        json.dumps({"type": k, "id": i}) + "||" + json.dumps(data)
        for k, i, data in (rows[:-1] if remove else rows)
    )


def review(after=None, frame="sheet", control=None):
    return check_reopened(
        source(200, True, 11.000000000000002),
        source(200, True, 11.000000000000002, 7),
        control or source(400, False, 11),
        after or source(400, False, 11, 7),
        frame=frame,
    )


status = review()
assert (
    not status["release"]
    and status["resave_matches_control"]
    and len(status["observed"]) == 4
)
blocked = 0
for options in [
    {"frame": None},
    {"after": source(401, False, 11, 7)},
    {"after": source(400, True, 11, 7)},
    {"after": source(400, False, 12, 7)},
    {"after": source(400, False, 11, 8)},
    {
        "after": source(400, False, 11, 7, True),
        "control": source(400, False, 11, 0, True),
    },
    {"after": source(400, False, 11, 7, False, True)},
    {"control": source(200, True, 11.000000000000002)},
]:
    try:
        review(**options)
    except ValueError:
        blocked += 1
    else:
        raise AssertionError("不应掩盖复开差异")
print(json.dumps({"passed": True, "blocked": blocked, "release": False}))
