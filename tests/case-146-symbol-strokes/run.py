import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from symbol_strokes import review_strokes


def bind(uid, x, y):
    return {"ref": uid.upper(), "label": "l" + uid, "pins": {uid + "-p": [x, y]}}


def part(uid, x, y, shape):
    return f'<g c_partid="part"><g c_partid="part_pin" id="{uid}-p"><path class="pin-bar" d="M {x} {-y} h 1"/></g><g id="{uid}-b">{shape}</g><text c_partid="part_attr" id="l{uid}"><tspan>{uid.upper()}</tspan></text></g>'


def vector(a, b):
    return (
        '<svg xmlns="http://www.w3.org/2000/svg">'
        + part("r1", 2, 8, a)
        + part("r2", 2, 2, b)
        + "</svg>"
    ).encode()


def stroke(points):
    return f'<polyline stroke="#a00" points="{points}"/>'


def rect(y):
    return f'<rect x="5" y="{y}" width="8" height="6" stroke="none"/><rect x="5" y="{y}" width="8" height="6" style="stroke:#933"/>'


bindings = {"r1": bind("r1", 2, 8), "r2": bind("r2", 2, 2)}
pairs = [["r1", "r2"]]


def review(a, b):
    return review_strokes(vector(a, b), bindings, pairs)["pairs"][0]


assert review(rect(-11), rect(-5))["segments"] == [[5, 5, 13, 5]]
assert review(rect(-11), rect(-4))["status"] == "no_shared_axis"
assert review(stroke("5,-7 5,-3 5,-6"), stroke("5,-1 5,-5"))["segments"] == [
    [5, 3, 5, 5]
]
assert review(stroke("5,-7 5,-3"), stroke("5,-3 5,-1"))["status"] == "no_shared_axis"
assert (
    review(stroke("5,-7 5,-3"), '<circle stroke="#aaa" r="2"/>')["status"] == "partial"
)
assert review(stroke("5,-7 5,-3"), stroke("5,-7 6,-6"))["status"] == "partial"
good = vector(rect(-11), rect(-5))
bad = [
    good.replace(b"r1-p", b"r3-p"),
    good.replace(b"M 2 -8", b"M 3 -8"),
    good.replace(b"R2", b"R3"),
    good.replace(b'<g id="r2-b"', b'<g transform="rotate(90)" id="r2-b"'),
    good.replace(b'width="8"', b'width="nan"'),
    good.replace(b"</svg>", b"<script/></svg>"),
    b"<!DOCTYPE svg>" + good,
    good.replace(b"</svg>", b'<g id="r1-p"/></svg>'),
    good[:-5],
]
blocked = 0
for data, requested in [(s, pairs) for s in bad] + [
    (good, []),
    (good, [["r1", "r3"]]),
    (good, pairs + [["r2", "r1"]]),
]:
    try:
        review_strokes(data, bindings, requested)
    except ValueError:
        blocked += 1
    else:
        raise AssertionError("未拦截无效输入")
print(json.dumps({"passed": True, "blocked": blocked, "release": False}))
