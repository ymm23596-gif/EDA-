import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from feedback_review import verify


def project(top="10kΩ", bottom="10kΩ", bom="yes"):
    def part(ref, val, flag):
        return f"[\nDESIGNATOR\n{ref}\nValue\n{val}\nAdd into BOM\n{flag}\n\n*\n]\n"

    return (
        part("U1", "REG", "yes")
        + part("R1", top, "yes")
        + part("R2", bottom, bom)
        + "(\nOUT\nU1-2\nR1-1\n)\n(\nFB\nU1-1\nR1-2\nR2-1\n)\n(\nGND\nR2-2\n)\n"
    )


def run(a, b, skip=False, target="1.6"):
    return verify(
        a,
        b,
        controller="U1",
        feedback="1",
        sense="2",
        upper="R1",
        lower="R2",
        ground="GND",
        vref="0.8",
        target=target,
        expect_dnp=skip,
    )


a = project()
assert run(a, a)["nominal_match"]
assert not run(a, a, target="1.5")["nominal_match"]
direct = project("0Ω", "10kΩ", "no")
assert run(direct, direct, True, "0.8")["bom_excluded"] == "R2"
extra = a.replace("U1-1", "Q2-1\nU1-1")
cases = [
    (a, direct, False),
    (a, a, True),
    (extra, extra, False),
    (a, a.replace("OUT", "OTHER"), False),
    (direct, direct, False),
]
for bad in [project(bottom="0Ω"), project(top="10mΩ"), project(top="NaNΩ")]:
    cases.append((bad, bad, False))
for x, y, skip in cases:
    try:
        run(x, y, skip)
    except ValueError:
        continue
    raise AssertionError("错误接线、单位或不装状态未被拦截")
print(json.dumps({"passed": True, "blocked": len(cases), "release": False}))
