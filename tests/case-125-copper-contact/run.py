import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from copper_review import contacts, via_inventory

names = ["Power", "POWER"]
pads = {
    "A": [["1", "Power", 1, 0, 0, 0, ["RECT", 10, 10, 0], "a"]],
    "B": [["2", "POWER", 2, 20, 0, 90, ["RECT", 12, 10, 0], "b"]],
}
expected = {"A.1": "Power", "B.2": "POWER"}
line = (
    "LINE",
    "l",
    {
        "netName": "POWER",
        "startX": 0,
        "startY": 0,
        "endX": 20,
        "endY": 0,
        "width": 5,
        "layerId": 1,
    },
)
via = (
    "VIA",
    "v",
    {
        "netName": "POWER",
        "viaType": "NORMAL",
        "centerX": 20,
        "centerY": 0,
        "holeDiameter": 4,
        "viaDiameter": 8,
    },
)


def check(rows, p=pads):
    return contacts(rows, p, expected, names, poured_scale=10)


assert not check([line])["geometric_path"]
r = check([line, via])
assert r["geometric_path"] and len(r["exact"]) == 2 and not r["release"]
assert not check([line, via], {"A": pads["A"]})["geometric_path"]
assert not check([line, via, ("ARC", "z", {"netName": "Power"})])["geometric_path"]
zone = (
    "POUR",
    "z",
    {"netName": "Power", "layerId": 1, "path": [[-6, -6, "L", 26, -6, 26, 6, -6, 6]]},
)
region = (
    "POURED",
    '["POURED","z"]',
    {
        "pourFill": [
            {
                "fill": True,
                "strokeWidth": 0,
                "path": [[-0.6, -0.6, "L", 2.6, -0.6, 2.6, 0.6, -0.6, 0.6]],
            }
        ]
    },
)
assert not check([zone, via])["geometric_path"]
assert check([zone, via, region])["geometric_path"]
region[2]["pourFill"][0]["path"].append(
    [1.5, 0, "ARC", 180, 2.5, 0, "ARC", 180, 1.5, 0]
)
assert not check([zone, via, region])["geometric_path"]
inv = via_inventory(
    [via],
    [
        ["v", "POWER", 20, 0, 4, 8, 0],
        ["e123e9", "GND", 0, 0, 4, 8, 0],
        ["foreign", "", 0, 0, 8, 8, 0],
    ],
    {"e1": "X", "e123": "Y"},
)
assert (
    inv["unknown"] == ["foreign"]
    and inv["embedded"][0]["ref"] == "Y"
    and not inv["changed"]
)
for f in (
    lambda: check([line, line]),
    lambda: contacts([], pads, expected, ["Power", "OTHER"]),
    lambda: via_inventory([via, via], [], {}),
):
    try:
        f()
    except ValueError:
        continue
    raise AssertionError("应拒绝")
print(
    json.dumps(
        {
            "passed": True,
            "exact": len(r["exact"]),
            "geometric": len(r["trial"]),
            "release": r["release"],
            "foreign": len(inv["unknown"]),
        }
    )
)
