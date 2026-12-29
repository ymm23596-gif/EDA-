import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

import base64
import hashlib
import re

from sheet_atlas import build_atlas


def layer(shift=0, net="NET", offset=0, extra="", nc=False):
    items = []
    groups = []
    for idx, u in enumerate(("a", "b")):
        x = 50 + idx * 150 + shift
        y = 100
        group = f'<g c_partid="part"><g id="{u}-p" c_partid="part_pin" noconnect="0"><path class="pin-bar" d="M {x} -100 h 1"/></g></g>'
        groups.append(group)
        items.append(
            {
                "uid": u,
                "ref": u.upper(),
                "anchor": [x + 5, y],
                "pins": [["1", "IN", nc, x + offset, y, u + "-p", net]],
            }
        )
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 -200 320 200">'
        + "".join(groups)
        + extra
        + "</svg>"
    )
    return {"items": items, "svg": svg.encode()}


original = layer()
pair = [["a", "b"]]


def build(curr, prior=original, pairs=pair):
    page = {"name": "页</script>", "current": curr, "pairs": pairs, "prior": prior}
    return build_atlas([page], "测试<图>", "A2", "A1")


out = build(layer(10))
assert "页</script>" not in out and "测试&lt;图&gt;" in out
assert "script src=" not in out and "img-src data:" in out
m = re.search(
    r'<script type="application/json" id="payload">(.*?)</script>', out, re.DOTALL
)
assert m
data = json.loads(m[1])
assert data["stats"] == {"pins": 2, "pairs": 1, "refs": 2}
assert data["pages"][0]["rows"][0][4][1] == [50, -100]
assert base64.b64decode(data["pages"][0]["prior"]["image"]) == original["svg"]
js = out.split("<script>", 1)[1].split("</script>", 1)[0]
digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
assert "sha256-" + digest in out
assert build(layer(), None, [])
wrong = layer()
wrong["items"][0]["pins"] = []
blocked = 0
for args in [
    (wrong,),
    (layer(), None),
    (layer(net="net"),),
    (layer(offset=2),),
    (layer(nc=True),),
    (layer(extra='<image href="https://example.invalid/test"/>'),),
    (layer(extra="<script/>"),),
    (layer(extra="<g id='a-p' c_partid='part_pin'/>"),),
    (layer(), original, [["a", "a"]]),
    (layer(), original, pair * 2),
]:
    try:
        build(*args)
    except ValueError:
        blocked += 1
    else:
        raise AssertionError("看图页绑定检查失效")
print(json.dumps({"passed": True, "blocked": blocked, "pins": 2, "release": False}))
