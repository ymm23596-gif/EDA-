import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from annotation_clearance import check_note


def example(x=15, r=18, y=3, style=""):
    shape = f'<ellipse id="leader" stroke="black" stroke-width="1" rx="{r}" ry="14" cx="13" cy="-7"/>'
    body = f'<g c_partid="part" {style}><g c_partid="part_pin" id="a-pin"/><polyline stroke="red" stroke-width="1" id="a-bar" points="{x} -{y} {x} -10"/></g>'
    return (
        '<svg xmlns="http://www.w3.org/2000/svg">'
        + shape
        + body
        + '<text id="name">R1</text></svg>'
    ).encode()


def check(v, users=None, region=(36, 2, 47, 8)):
    return check_note(v, "leader", users or {"a": ["a-bar"]}, {"name": region})


good = check(example())
assert good["not_enclosed"] == good["not_clear"] == [] and good["release"] is False
assert check(example(31))["not_enclosed"] == ["a-bar"]
assert check(example(), region=(26, 6, 31, 9))["not_clear"] == ["name"]
blocked = 0
for args in [
    (example(r=-1),),
    (example(), {"a": ["a-z"]}),
    (example(style='transform="translate(1 1)"'),),
    (example(), {"b": ["a-bar"]}),
    (example(), None, (1, 2, 1, 3)),
]:
    try:
        check(*args)
    except ValueError:
        blocked += 1
    else:
        raise AssertionError("无效说明圈输入未被拦截")
print(json.dumps({"passed": True, "blocked": blocked, "release": False}))
