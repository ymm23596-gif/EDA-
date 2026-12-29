import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from symbol_strokes import review_strokes


def fixture(offset, extra="", width=1):
    text = []
    bind = {}
    for k, delta in [("a", 0), ("b", offset)]:
        x = 20 + delta
        mark = f'<ellipse stroke="#933" stroke-width="1" cx="{x + 8}" cy="-13" rx="1.5" ry="1.5" id="{k}-dot"/>'
        rect = f'<rect stroke="#933" stroke-width="{width}" x="{x}" y="-20" width="12" height="10" id="{k}-r"/>'
        text.append(
            f'<g c_partid="part"><g id="{k}-p" c_partid="part_pin"><path class="pin-bar" d="M {x - 5} -15 h 5"/></g>{mark}{rect}<text c_partid="part_attr" id="l{k}">{k}</text>{extra if k == "a" else ""}</g>'
        )
        bind[k] = {"ref": k, "label": "l" + k, "pins": {k + "-p": [x - 5, 15]}}
    page = (
        '<svg xmlns="http://www.w3.org/2000/svg">' + "".join(text) + "</svg>"
    ).encode()
    return review_strokes(page, bind, [["a", "b"]])["pairs"][0]


assert fixture(12)["status"] == "coincident"
s = fixture(20)
assert s["status"] == "separate_envelopes" and s["axis_gap"] == 7
assert s["stroke_boxes"] == [[19.5, 9.5, 32.5, 20.5], [39.5, 9.5, 52.5, 20.5]]
assert fixture(20, width=8)["axis_gap"] == 0
assert (
    fixture(
        20,
        '<ellipse id="a-dot2" stroke="#933" stroke-width="2" cx="38" cy="-15" rx="2" ry="2"/>',
    )["status"]
    == "partial"
)
assert fixture(20, '<path d="M 2 3 H 9" stroke="black"/>')["axis_gap"] is None
assert (
    fixture(
        20,
        '<polyline points="29 10 34 10" stroke="#933" stroke-width="4" id="a-line"/>',
    )["axis_gap"]
    == 3.5
)
print(json.dumps({"passed": True, "axis_gap": 7, "release": False}))
