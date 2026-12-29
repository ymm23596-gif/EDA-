import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from svg_reopen import compare_previews


def make(text="X", p="1", token="aaaaaaaaaaaaaaaa", tail="", obj="c-1"):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg"><g id="{obj}"><text id="{token}" c_partid="part_attr" transform="rotate(0,{p},2)">{text}</text><path d="M {p} 2 h 3"/>{tail}</g></svg>'
    ).encode()


a, b = "aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb"


def inspect(new, old=None, ids=("c-1",)):
    return compare_previews(make() if old is None else old, new, stable_ids=ids)


result = inspect(make(token=b, p="1.000000000001"))
assert (
    result["renderer_ids"] == {"text": 1}
    and result["precision"] == {"transform": 1, "d": 1}
    and result["max_delta"] < 1e-8
)
assert not inspect(make())["precision"]
blocked = 0
for args in [
    (make(text="Y"),),
    (make(p="1.1"),),
    (make(token=b), make(), [a]),
    (make(obj="c-2"),),
    (make(tail="<path/>"),),
    (
        make(token=b, tail='<g fill="url(#aaaaaaaaaaaaaaaa)"/>'),
        make(tail='<g fill="url(#aaaaaaaaaaaaaaaa)"/>'),
    ),
    (make().replace(b"h 3", b"v 3"),),
    (make(), make(), []),
]:
    try:
        inspect(*args)
    except ValueError:
        blocked += 1
    else:
        raise AssertionError("未识别内容变化")
print(json.dumps({"passed": True, "blocked": blocked, "release": False}))
