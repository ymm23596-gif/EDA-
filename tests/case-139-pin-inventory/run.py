import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

from pin_inventory import audit_pin_inventory


def net(label="Bus"):
    blocks = []
    for ref in ["U1", "J2", "M3"]:
        blocks.append(
            "\n".join(
                [
                    "[",
                    "DESIGNATOR",
                    ref,
                    "Unique ID",
                    "ID" + ref,
                    "FOOTPRINT",
                    "P",
                    "",
                    "*",
                    "]",
                ]
            )
        )
    return "\n".join(["PROTEL NETLIST 2.0", *blocks, "(", label, "U1-1", "J2-A", ")"])


def page(key, unit, mark):
    records = [("DOCHEAD", None, {"docType": "SCH_PAGE", "uuid": key})]
    for ref, comp, _, _pins in unit:
        records.extend(
            [
                ("COMPONENT", comp, {}),
                (
                    "ATTR",
                    comp + "a",
                    {"parentId": comp, "key": "Designator", "value": ref},
                ),
            ]
        )
    if mark:
        records.append(
            ("ATTR", "flag", {"key": "NO_CONNECT", "value": "yes", "parentId": "c-p2"})
        )
    return {
        "rows": unit,
        "source": "\n".join(
            json.dumps({"type": k, "id": u}) + "||" + json.dumps(r) + "|"
            for k, u, r in records
        ),
    }


a = page(
    "a",
    [
        ["U1", "c", "IDU1", [["1", "S", False, 3, 1, "c-p1", "IN"]]],
        ["J2", "j", "IDJ2", [["A", "SIG", False, 3, 2, "j-a", "Passive"]]],
    ],
    False,
)
b = page(
    "b",
    [
        ["U1", "c", "IDU1", [["2", "DNC", True, 4, 5, "c-p2", "IN"]]],
        ["M3", "h", "IDM3", []],
    ],
    True,
)


def placement(ref, pads):
    return [
        ref,
        "pkg",
        "key" + ref,
        1,
        2,
        1,
        0,
        [
            [n, signal, 1, 0, 0, 0, ["RECT", 3, 2, 0], ident, None, False, 0, 0]
            for n, signal, ident in pads
        ],
    ]


pcb = [
    placement("U1", [("1", "Bus", "a"), ("1", "Bus", "b"), ("2", "", "c")]),
    placement("J2", [("A", "Bus", "d")]),
    placement("M3", []),
]
plain = net()


def run(s=plain, p=plain, pages=(a, b), lands=pcb, holes=None):
    return audit_pin_inventory(
        s,
        p,
        ["a", "b"],
        list(pages),
        lands,
        no_pins=({"M3": "定位孔"} if holes is None else holes),
    )


r = run()
assert (
    r["refs"],
    r["units"],
    r["pins"],
    r["pads"],
    r["connected"],
    r["nc"],
    r["shared_numbers"],
) == (3, 4, 3, 4, 2, 1, 1)
assert r["pending"] == 0 and not r["release"]
assert run(s=net("BUS"))["counts"] == {"仅大小写不同": 2}
fork = deepcopy(pcb)
fork[0][-1][1][1] = "W"
assert run(lands=fork)["findings"][0]["wrong_pads"] == ["b"]
open_pin = deepcopy(b["rows"])
open_pin[0][-1][0][2] = False
assert run(pages=(a, page("b", open_pin, False)))["counts"] == {"悬空未标 NC": 1}
tied = plain.replace("U1-1", "U1-1\nU1-2")
assert run(s=tied, p=tied)["counts"]["NC 脚带网络"] == 1
invalid = deepcopy(pcb)
invalid[0][-1][1][7] = "a"
mismatch = deepcopy(a)
mismatch["rows"][0][2] = "IDJ2"
bad = deepcopy(b)
bad["rows"][0][-1][0][0] = "1"
cut = deepcopy(pcb)
cut[0][-1].pop()
reject = 0
for fn in [
    lambda: run(pages=[a]),
    lambda: run(pages=[a, a]),
    lambda: run(pages=[a, bad]),
    lambda: run(pages=[mismatch, b]),
    lambda: run(pages=[a, page("b", b["rows"], False)]),
    lambda: run(pages=[a, {**b, "rows": b["rows"][:1]}]),
    lambda: run(lands=pcb[:2]),
    lambda: run(lands=invalid),
    lambda: run(lands=cut),
    lambda: run(p=plain.replace("IDJ2", "IDM3")),
    lambda: run(holes={}),
    lambda: run(s=plain.replace("U1-1", "U1-1\nU1-3")),
]:
    try:
        fn()
    except ValueError:
        reject += 1
    else:
        raise AssertionError("未拦截证据异常")
print(
    json.dumps(
        {
            "passed": True,
            "rejected": reject,
            "pins": r["pins"],
            "pads": r["pads"],
            "release": False,
        }
    )
)
