import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from coordinate_review import coordinate_review


def page(x, end=None, extra=None, cross=0, key="page", typo=False):
    data = [
        ("DOCHEAD", None, {"docType": "SCH_PAGE", "uuid": key}),
        ("COMPONENT", "c", {"x": x, "y": -10, "partId": "misc.1"}),
        (
            "ATTR",
            "a",
            {
                "key": "Designator",
                "parentId": "c",
                "value": "R0" if typo else "R1",
                "x": x,
                "y": -12,
                "valueVisible": True,
            },
        ),
        ("WIRE", "w", {}),
        (
            "LINE",
            "l",
            {
                "lineGroup": "w",
                "startX": 5,
                "startY": -10,
                "endX": x - 2 if end is None else end,
                "endY": -10,
            },
        ),
        ("WIRE", "w2", {}),
        (
            "LINE",
            "z",
            {
                "lineGroup": "w2",
                "startX": cross,
                "startY": -15,
                "endX": cross,
                "endY": -5,
            },
        ),
    ]
    if extra:
        data.append(
            ("ATTR", extra, {"key": "Relevance", "parentId": "w", "value": "[]"})
        )
    return "|\n".join(
        json.dumps({"id": i, "type": k}) + "||" + json.dumps(row) for k, i, row in data
    )


def pins(x):
    return {"c": {"c-p": [x - 2, 10]}}


net = {"R1": {"1": "REF"}}


def trial(
    target=25,
    snapshot=None,
    pin=None,
    raw=None,
    control=None,
    other=net,
    cross=0,
    plan=None,
    known=(),
    initial=(),
    current=(),
):
    proposed = plan or {
        "c": {"x": [15, target]},
        "a": {"x": [15, target]},
        "l": {"endX": [13, target - 2]},
    }
    return coordinate_review(
        raw or page(15, cross=cross),
        control or page(15, cross=cross, extra="generated"),
        snapshot or page(target, cross=cross, extra="other"),
        proposed,
        pins(15),
        pins(target) if pin is None else pin,
        net,
        other,
        [] if initial == () else initial,
        [] if current == () else current,
        generated_names=known,
    )


v = trial()
assert (
    v["moved_pins"] == v["native_fields"] == 1
    and v["compared"] == 6
    and v["release"] is False
)
assert trial(cross=9)["unchanged_netlist"]
bad = [
    {"control": page(16)},
    {"control": page(15)},
    {"snapshot": page(25, extra="x", typo=True)},
    {"snapshot": page(25, end=14, extra="x")},
    {"pin": pins(15)},
    {"pin": {}},
    {"cross": 18},
    {"cross": 23},
    {"target": 5},
    {"target": 7},
    {"other": {"R1": {"1": "ref"}}},
    {"raw": page(15, key="other")},
    {"plan": {"a": {"value": ["R1", "R0"]}}},
    {"plan": {"a": {"x": [5, 25]}}},
]
flag = {"parentId": "c", "key": "Name", "x": 25, "y": -9, "value": None}
auto = (
    page(25, extra="x")
    + "|\n"
    + json.dumps({"id": "auto", "type": "ATTR"})
    + "||"
    + json.dumps(flag)
)
notice = [
    {"type": "warn", "rule": "G", "primitives": [{"sheet": "page", "primitiveId": "c"}]}
]
fault = [
    {
        "type": "error",
        "rule": "H",
        "primitives": [{"sheet": "page", "primitiveId": "c"}],
    }
]
assert (
    trial(snapshot=auto, known=[flag], initial=notice, current=notice)[
        "generated_names"
    ]
    == 1
)
bad += [
    {"known": [flag]},
    {"known": [{**flag, "value": "other"}], "snapshot": auto},
    {"known": [flag, flag], "snapshot": auto},
    {"snapshot": auto},
    {"known": [flag], "snapshot": auto, "current": fault},
    {"initial": notice, "current": []},
    {"initial": notice, "current": [{**notice[0], "rule": "R"}]},
    {"initial": fault, "current": fault},
    {"initial": None},
]
blocked = 0
for args in bad:
    try:
        trial(**args)
    except ValueError:
        blocked += 1
    else:
        raise AssertionError("未拦截错误输入")
print(json.dumps({"passed": True, "blocked": blocked, "release": False}))
