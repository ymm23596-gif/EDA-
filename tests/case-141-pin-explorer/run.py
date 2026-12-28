import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pin_explorer import build_explorer


def net(label):
    header = "PROTEL NETLIST 2.0\n"
    for ref in ("U1", "J1"):
        header += (
            "[\nDESIGNATOR\n"
            + ref
            + "\nUnique ID\nid"
            + ref
            + "\nFOOTPRINT\nP\n\n*\n]\n"
        )
    return header + "(\n" + label + "\nU1-1\nJ1-A\n)"


units = [
    [
        "U1",
        "u",
        "idU1",
        [
            ["1", "V", False, 3, 4, "u-p1", "IN"],
            ["2", "NC", True, 5, 6, "u-p2", "Passive"],
        ],
    ],
    ["J1", "j", "idJ1", [["A", "Power", False, 20, 20, "j-p0", "Passive"]]],
]
doc = [
    ("DOCHEAD", None, {"docType": "SCH_PAGE", "uuid": "pu"}),
    ("ATTR", "nc", {"parentId": "u-p2", "key": "NO_CONNECT", "value": "yes"}),
]
for ref, key, _, pins in units:
    doc.extend(
        [
            ("COMPONENT", key, {}),
            ("ATTR", key + "-d", {"parentId": key, "key": "Designator", "value": ref}),
        ]
    )
source = "\n".join(
    json.dumps({"type": q, "id": i}) + "||" + json.dumps(v) + "|" for q, i, v in doc
)
pads = []
for ref, key, _, pins in units:
    pads.append(
        [
            ref,
            "fp",
            key,
            0,
            0,
            1,
            0,
            [
                [
                    p[0],
                    "" if p[2] else "PWR",
                    1,
                    0,
                    0,
                    0,
                    ["RECT", 2, 2, 0],
                    p[5],
                    None,
                    False,
                    0,
                    0,
                ]
                for p in pins
            ],
        ]
    )
args = (
    net("Pwr"),
    net("PWR"),
    [{"uuid": "pu", "name": "供电"}],
    [{"source": source, "rows": units}],
    pads,
)
literal = "供电 </script><b> U1 & J1"
s = build_explorer(*args, title=literal, notes={("U1", "2"): "手册要求悬空"})
assert literal not in s and s.count("</script>") == 2 and 'src="http' not in s
obj = json.loads(s.split('id="data">', 1)[1].split("</script>", 1)[0])
assert (
    obj["title"] == literal
    and obj["audit"]["pending"] == 2
    and not obj["audit"]["release"]
)
assert len(obj["items"]) == 3 and obj["pages"] == ["供电"]
assert next(r for r in obj["items"] if r[1:3] == ["U1", "2"])[-1] == "手册要求悬空"
rejected = 0
for notes in [{("U7", "2"): "无此位号"}, {("U1", "2"): ""}]:
    try:
        build_explorer(*args, title="test", notes=notes)
    except ValueError:
        rejected += 1
    else:
        raise AssertionError("未知或空附注")
print(
    json.dumps(
        {
            "passed": True,
            "blocked": rejected,
            "pins": 3,
            "differences": 2,
            "release": False,
        }
    )
)
