import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

import s1
import s2
import s3
import s4
import s5
import s6
import s8
import s10
import s11
import s12
import s14


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(fn.__name__)


assert "high_voltage" in s1.triggers({"requirements_baseline": ["high-voltage"]})
reject(s1.triggers, {"safety_scope": {"mains": "false"}})
for name, protocol in [
    ("USB_C", "Type-C"),
    ("１００ＢＡＳＥ－ＴＸ", "Ethernet"),
    ("USB-C PD", "Type-C"),
]:
    assert s4.detect({"protocol": name}) == protocol
    assert "接口" in s2.triggers(
        {"pcb_preflight": {"handoff": {"M06": {"networks": {"a": {"protocol": name}}}}}}
    )
reject(s3.plan, {"packages": {"U1": "ＦＢＧＡ"}}, {})
reject(s5.plan, {"process": {"board_type": "Rigid Flex"}}, {})
assert s6.protocol({"protocol": "PCIe Gen4"}) == "pcie"
assert s6.budget({"limit": 0.3, "a": 0.1, "b": 0.2}, "demo", ["a", "b"]) == 0
reject(s6.budget, {"limit": 1e-11, "a": 2e-11}, "small", ["a"])
issues = []
s8.inspect([{"code": "A", "lifecycle": "量产"}], [{"code": "B"}], issues)
assert any("BOM" in i for i in issues)
level = {"rigor_level": "L2"}
assert s10.binding(level, {}) != s10.binding(level, {"checks": {"1.1": "new"}})
part = {"pins": {"1": {"role": "VDD"}, "2": {"role": "vdd"}}}
reject(s12.remap, "U", part, part, {})
reject(
    s11.crosscheck,
    {
        "data": {"pins": {"1": {"group": "io"}, "2": {"group": "io"}}},
        "symbol": {"io": {"1": {"group": "io"}, "2": {"group": "io"}}},
        "footprint": {
            "pads": {key: {"x": 1, "y": 1, "w": 1, "h": 1} for key in ("1", "2")}
        },
    },
)


def same():
    list(
        s14.variants(
            {
                "analysis": "s14",
                "resistors": {"R": {"ohm": 1}},
                "scenarios": [
                    {"name": n, "kind": "normal", "ohm": {"R": 2}}
                    for n in ["Run", "RUN"]
                ],
                "fixed_v": {},
            }
        )
    )


reject(same)
print(
    json.dumps(
        {
            "passed": True,
            "protocol_aliases": 3,
            "fractional_boundary": True,
            "changed_evidence": True,
        }
    )
)
