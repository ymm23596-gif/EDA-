import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

from land_review import pair_land, single_row_header


def pad(i, x, y, angle=0, shape=None, layer=1, hole=None):
    return [
        str(i),
        "N" + str(i),
        layer,
        x,
        y,
        angle,
        shape or ["RECT", 30, 40, 0],
        "part-a" + str(i),
        hole,
        True,
        0,
        0,
    ]


def component(pads):
    return ["Z1", "test", "part-a", 0, 0, 1, 0, pads]


def near(a, b):
    assert abs(a - b) < 1e-7


base = component([pad(1, -50, 0), pad(2, 50, 0)])
ref = {
    "ref": "Z1",
    "source": "synthetic",
    "page": 1,
    "along": 0.762,
    "across": 1.016,
    "gap": 1.778,
}
r = pair_land(base, ref)
near(r["drawn_fraction"], 1)
near(r["actual"]["pitch"], 2.54)
turned = component([pad(1, 0, 50, -90), pad(2, 0, -50, -90)])
assert pair_land(turned, ref) == r
swap = component(
    [pad(1, 0, 50, 0, ["RECT", 40, 30, 0]), pad(2, 0, -50, 0, ["RECT", 40, 30, 0])]
)
assert pair_land(swap, ref) == r
near(pair_land(base, {**ref, "gap": 2.54})["drawn_fraction"], 0.5)
near(pair_land(base, {**ref, "gap": 4})["drawn_fraction"], 0)
assert r["release"] is False
header = component(
    [pad(i, 0, i * 100, 90, ["ELLIPSE", 62, 62], 12, ["ROUND", 40]) for i in [1, 3, 2]]
)
spec = {
    "ref": "Z1",
    "source": "synthetic",
    "page": 2,
    "count": 3,
    "hole": 1.016,
    "pin_side": 0.6,
    "pitch": 2.54,
}
check = single_row_header(header, spec)
near(check["pins"][1]["pitch_delta"], 0)
near(check["pins"][1]["diametral_margin"], 1.016 - 0.6 * 2**0.5)
assert check["pins"][0]["pitch"] is None and check["release"] is False
bad = 0
for item, draw, call, errors in [
    (
        base,
        ref,
        pair_land,
        [
            (1, 3, -20),
            (1, 5, 45),
            (0, 6, ["RECT", 50, 80, 0]),
            (1, 2, 2),
            (1, 7, "part-a1"),
            (1, 8, ["ROUND", 10]),
            (1, 6, ["RECT", 30, 40, 12]),
        ],
    ),
    (
        header,
        spec,
        single_row_header,
        [
            (2, 3, 1),
            (0, 8, ["SLOT", 30, 50]),
            (2, 9, False),
            (2, 10, 0.5),
            (2, 0, "5"),
            (2, 4, 320),
        ],
    ),
]:
    for idx, key, value in errors:
        q = deepcopy(item)
        q[7][idx][key] = value
        try:
            call(q, draw)
        except ValueError:
            bad += 1
        else:
            raise AssertionError((idx, key, value))
assert bad == 13
print(json.dumps({"passed": True, "rejected": bad, "release": False}))
