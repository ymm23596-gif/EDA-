import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

from pin_roles import audit_pin_roles


def board(net="RAIL", spare=False, other="RAIL", fit="yes"):
    lines = ["PROTEL NETLIST 2.0"]
    for r in ["U1", "J2"]:
        data = {
            "DESIGNATOR": r,
            "Unique ID": "id" + r,
            "FOOTPRINT": "P",
            "Manufacturer Part": "Demo" + r,
            "Convert to PCB": "yes",
            "Add into BOM": fit if r == "J2" else "yes",
        }
        lines += ["[", *(s for kv in data.items() for s in kv), "", "*", "]"]
    nets = {}
    for val, id_ in [(other, "J2-1"), (net, "U1-1"), ("GND" if spare else "", "U1-2")]:
        if val:
            nets.setdefault(val, []).append(id_)
    for n, v in nets.items():
        lines += ["(", n, *v, ")"]
    return "\n".join(lines)


data = {
    "U1": {
        "uid": "idU1",
        "pins": [
            {"pinNumber": "1", "pinName": "V", "noConnected": False},
            {"pinNumber": "2", "pinName": "DNC", "noConnected": True},
        ],
        "pads": [
            {"id": "a", "number": "1", "net": "RAIL"},
            {"id": "b", "number": "1", "net": "RAIL"},
            {"id": "c", "number": "2", "net": ""},
        ],
    }
}
rules = [
    {
        "ref": "U1",
        "source": "合成手册 p.3",
        "mpn": "DemoU1",
        "footprint": "P",
        "mode": "外供",
        "pins": [
            {
                "number": "1",
                "name": "V",
                "role": "supply",
                "net": "RAIL",
                "anchor": ["J2", "1"],
            },
            {"number": "2", "name": "DNC", "role": "isolated"},
        ],
    }
]


BASE = board()


def run(s=BASE, p=BASE, d=data, r=rules):
    return audit_pin_roles(s, p, d, r)


good = run()
assert good["checked"] == 2 and good["pending"] == 0 and not good["release"]
empty = deepcopy(data)
empty["U1"]["pins"][0]["noConnected"] = True
for pad in empty["U1"]["pads"]:
    pad["net"] = ""
result = run(board(""), board(""), empty)
assert result["pending"] == 1 and result["rows"][0]["issues"] == [
    "供电脚标为 NC",
    "供电脚缺少连接",
]
assert "网表不一致" in run(p=board(""))["rows"][0]["issues"]
assert "供电脚网络错误" in run(s=board("X"), p=board("X"))["rows"][0]["issues"]
assert "应悬空的脚有连接" in run(s=board(spare=True))["rows"][1]["issues"]
assert "对端不在目标网络" in run(p=board(other="OTHER"))["rows"][0]["issues"]
bad = deepcopy(data)
bad["U1"]["pads"][1]["net"] = "PWR"
bad["U1"]["pins"][1]["noConnected"] = False
assert run(d=bad)["pending"] == 2


def variant(**kw):
    return [{"ref": "U1", **rules[0], **kw}]


def change_pin(**kw):
    return variant(pins=[{**rules[0]["pins"][0], **kw}])


def change_data(**kw):
    return {"U1": {**data["U1"], **kw}}


reject = 0
for test in [
    lambda: run(d={}),
    lambda: run(r=[]),
    lambda: run(r=rules * 2),
    lambda: run(p=board(fit="no"), s=board(fit="no")),
    lambda: run(r=variant(pins=[])),
    lambda: run(r=variant(source="")),
    lambda: run(r=variant(mpn="other")),
    lambda: run(r=variant(footprint="other")),
    lambda: run(r=change_pin(anchor=["U1", "3"])),
    lambda: run(r=change_pin(role="isolated")),
    lambda: run(r=change_pin(anchor=None)),
    lambda: run(r=change_pin(role="optional")),
    lambda: run(r=change_pin(name="NC")),
    lambda: run(r=variant(pins=rules[0]["pins"] * 2)),
    lambda: run(d=change_data(uid="other")),
    lambda: run(d=change_data(pins=data["U1"]["pins"] * 2)),
    lambda: run(d=change_data(pads=data["U1"]["pads"][:2])),
    lambda: run(d=change_data(pads=data["U1"]["pads"] * 2)),
    lambda: run(d=change_data(pins=[{"pinNumber": "1", "noConnected": 1}])),
    lambda: run(s=board() + "\n(\nY\nU1-1\n)"),
]:
    try:
        test()
    except ValueError:
        reject += 1
    else:
        raise AssertionError("异常证据未拦截")
print(
    json.dumps(
        {
            "passed": True,
            "blocked": reject,
            "pins": good["checked"],
            "unconnected": result["pending"],
            "release": False,
        }
    )
)
