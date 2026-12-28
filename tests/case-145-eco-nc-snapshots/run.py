import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

from eco_review import compare_pin_snapshots


def snapshot(status):
    net = (
        "PROTEL NETLIST 2.0\n[\nDESIGNATOR\nU1\nUnique ID\nU\nFOOTPRINT\nQFN\n\n*\n]\n(\nRAIL\nU1-1\nU1-2\n"
        + ("U1-3\n" if status == "joined" else "")
        + ")"
    )
    pins = [
        ["1", "VDD", False, 0, 0, "p-1", "PWR"],
        ["2", "A", False, 0, 5, "p-2", "PWR"],
    ]
    doc = [
        ("DOCHEAD", None, {"docType": "SCH_PAGE", "uuid": "a"}),
        ("COMPONENT", "p", {}),
        ("ATTR", "d", {"key": "Designator", "parentId": "p", "value": "U1"}),
    ]
    if status != "absent":
        pins.append(["3", "B", status == "nc", 0, 10, "p-3", "PWR"])
        if status == "nc":
            doc.append(
                (
                    "ATTR",
                    "mark",
                    {"parentId": "p-3", "key": "NO_CONNECT", "value": "yes"},
                )
            )
    source = "\n".join(
        json.dumps({"id": i, "type": t}) + "||" + json.dumps(b) + "|" for t, i, b in doc
    )
    pads = [
        [
            n,
            "" if nc or (n == "3" and status == "open") else "RAIL",
            1,
            x,
            y,
            0,
            ["RECT", 1, 1, 0],
            key,
            None,
            False,
            0,
            0,
        ]
        for n, _, nc, x, y, key, _ in pins
    ]
    return {
        "board": "B",
        "data_kind": "fixture",
        "manifest": ["a"],
        "schematic": net,
        "pcb": net,
        "snapshots": [{"rows": [["U1", "p", "U", pins]], "source": source}],
        "placements": [["U1", "F", "id", 0, 0, 1, 0, pads]],
    }


nc, add, absent = map(snapshot, ("nc", "joined", "absent"))
other = deepcopy(add)
other["single_reads"] = [["a", "U1", "3", "p-3", True]]
v = compare_pin_snapshots(nc, other)
[row] = v["pins"]
assert (
    row["before"] is None
    and row["before_state"] == "NC"
    and row["after"] == "RAIL"
    and row["after_state"] == "已连接"
)
assert v["inventory_after"]["pending"] == 1 and not v["release"]
assert (
    v["nets_before"] == {"RAIL": ["U1.1", "U1.2"]}
    and v["nets_after"]["RAIL"][-1] == "U1.3"
)
assert compare_pin_snapshots(absent, nc)["pins"][0]["before_state"] == "缺脚"
assert compare_pin_snapshots(nc, absent)["pins"][0]["after_state"] == "缺脚"
assert not compare_pin_snapshots(nc, nc)["pins"]
blocked = 0
for wrong in [
    snapshot("open"),
    dict(nc, pcb=add["pcb"]),
    dict(add, board="other"),
    dict(add, data_kind="live"),
    dict(add, snapshots=[]),
    {},
]:
    try:
        compare_pin_snapshots(nc, wrong)
    except ValueError:
        blocked += 1
    else:
        raise AssertionError("比较时混入了错误的输入")
print(json.dumps({"passed": True, "blocked": blocked, "pending": 1, "release": False}))
