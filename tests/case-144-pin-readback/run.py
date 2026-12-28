import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pin_explorer import build_explorer
from pin_inventory import audit_pin_inventory

net = "PROTEL NETLIST 2.0\n[\nDESIGNATOR\nU1\nUnique ID\nuid\nFOOTPRINT\nQ\n\n*\n]\n(\nSUPPLY\nU1-1\nU1-2\n)"
pins = [
    ["1", "IN", False, 1, 1, "p-a", "POWER"],
    ["2", "V", False, 1, 2, "p-b", "POWER"],
    ["3", "NC", True, 1, 3, "p-c", "PASSIVE"],
]
pads = [
    [
        "U1",
        "Q",
        "chip",
        0,
        0,
        1,
        0,
        [
            [
                n,
                "" if nc else "SUPPLY",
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
        ],
    ]
]


def snapshots(extra=None):
    rows = [
        ("DOCHEAD", None, {"docType": "SCH_PAGE", "uuid": "a"}),
        ("COMPONENT", "p", {}),
        ("ATTR", "des", {"parentId": "p", "key": "Designator", "value": "U1"}),
        ("ATTR", "on", {"parentId": "p-c", "key": "NO_CONNECT", "value": "yes"}),
        ("ATTR", "off", {"parentId": "p-a", "key": "NO_CONNECT", "value": "no"}),
    ]
    if extra:
        rows.append(
            (
                "ATTR",
                "extra",
                {"parentId": extra[0], "key": "NO_CONNECT", "value": extra[1]},
            )
        )
    data = "\n".join(
        json.dumps({"type": t, "id": i}) + "||" + json.dumps(b) + "|"
        for t, i, b in rows
    )
    return [{"source": data, "rows": [["U1", "p", "uid", pins]]}]


probe = ["a", "U1", "1", "p-a", True]


def run(samples, extra=None):
    return audit_pin_inventory(
        net, net, ["a"], snapshots(extra), pads, single_reads=samples
    )


assert run(None)["pending"] == 0 and "single_reads" not in run(None)
assert run([[*probe[:4], False]])["pending"] == 0
verified = run([probe, ["a", "U1", "3", "p-c", True]])
assert (
    verified["pending"] == 1 and verified["single_reads"] == 2 and verified["nc"] == 1
)
[finding] = verified["findings"]
assert (
    finding["single_noConnected"]
    and not finding["noConnected"]
    and finding["schematic"] == finding["pcb"] == "SUPPLY"
)
assert "单脚接口" in finding["issues"][0]
doc = build_explorer(
    net,
    net,
    [{"name": "power", "uuid": "a"}],
    snapshots(),
    pads,
    title="样例",
    single_reads=[probe],
)
assert finding["issues"][0] in doc and '"single_reads":1' in doc
bad = [
    ([probe, probe], None),
    ([["b", *probe[1:]]], None),
    ([["a", "U2", *probe[2:]]], None),
    ([["a", "U1", "3", *probe[3:]]], None),
    ([[*probe[:4], "true"]], None),
    ([probe[:3]], None),
    (None, ("p-c", "no")),
    (None, ("p-z", "no")),
    (None, ("p-b", "maybe")),
]
for args in bad:
    try:
        run(*args)
    except ValueError:
        pass
    else:
        raise AssertionError(args)
print(
    json.dumps(
        {"passed": True, "inconsistent": 1, "blocked": len(bad), "release": False}
    )
)
