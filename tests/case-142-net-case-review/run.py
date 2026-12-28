import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

from net_case_review import audit_case_rename


def net(label, other=None):
    h = "PROTEL NETLIST 2.0\n"
    for r in ("U1", "J1"):
        h += "[\nDESIGNATOR\n" + r + "\nUnique ID\nid" + r + "\nFOOTPRINT\nP\n\n*\n]\n"
    if other:
        return h + "(\n" + label + "\nU1-1\n)\n(\n" + other + "\nJ1-1\n)"
    return h + "(\n" + label + "\nU1-1\nJ1-1\n)"


def stream(
    label, *, rule="PWR", trace=None, shift=0, board="board", extra=False, mark="Pwr"
):
    def record(k, i, **kwargs):
        return (
            json.dumps({"type": k, "id": json.dumps(i) if isinstance(i, list) else i})
            + "||"
            + json.dumps(kwargs)
            + "|"
        )

    rows = [
        record("DOCHEAD", None, docType="PCB", uuid=board, updateTime=len(label)),
        record("NET", ["NET", ""]),
        record("RULE_SELECTOR", ["RULE_SELECTOR", ["NET", ""]]),
        record("NET", ["NET", "PWR"]),
        record("RULE_SELECTOR", ["RULE_SELECTOR", ["NET", rule]], order=1),
        record("PAD_NET", ["PAD_NET", "a", "1", "p"], padNet=label),
        record("PAD_NET", ["PAD_NET", "b", "1", "q"], padNet="PWR"),
        record("LINE", "l", netName=trace or label, startX=20 + shift),
        record("VIA", "v", netName=label),
        record("FILL", "f", netName=label),
        record("POUR", "p", netName=label),
        record("ATTR", "text", value=mark),
    ]
    if extra:
        rows.append(record("NET", ["NET", "Pwr"]))
    return "\n".join(rows)


old = {"schematic": net("Pwr"), "pcb": net("Pwr", "PWR"), "source": stream("Pwr")}
new = {"schematic": net("PWR"), "pcb": net("PWR"), "source": stream("PWR")}
actions = {"PWR": ["Pwr", "PWR"]}
ok = audit_case_rename(old, new, actions)
assert ok["endpoints"] == {"PWR": 2} and ok["records"] == 12 and not ok["release"]
assert set(ok["changed"]) == {"VIA", "LINE", "PAD_NET", "FILL", "POUR"}
assert (
    audit_case_rename(dict(old, source=stream("Pwr", rule="Pwr")), new, actions)[
        "changed"
    ]["RULE_SELECTOR"]
    == 1
)
checks = 0


def block(left=old, right=new, plan=actions):
    global checks
    try:
        audit_case_rename(deepcopy(left), deepcopy(right), plan)
    except ValueError:
        checks += 1
    else:
        raise AssertionError("改名边界漏检")


for effect in [
    {"shift": 1},
    {"rule": "Pwr"},
    {"trace": "Pwr"},
    {"mark": "PWR"},
    {"board": "new"},
    {"extra": True},
]:
    block(right=dict(new, source=stream("PWR", **effect)))
block(left=dict(old, source=stream("Pwr", extra=True)))
block(left=dict(old, schematic=net("Pwr", "PWR")))
block(left=dict(old, pcb=net("pWR")))
block(right=dict(new, schematic=net("Pwr")))
block(right=dict(new, pcb=net("PWR").replace("J1-1", "J1-2")))
block(right=dict(new, pcb=net("PWR").replace("idU1", "idU2")))
block(
    right=dict(new, source=stream("PWR").replace('"padNet": "PWR"', '"padNet": "NC"'))
)
block(plan={"PWR": ["PWR", "GND"]})
block(plan={})
block(left=new)
print(
    json.dumps(
        {"passed": True, "blocked": checks, "objects": ok["records"], "release": False}
    )
)
