import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rating_review import audit_ratings, verify_scope


def sample(power):
    return (
        "PROTEL NETLIST 2.0\n[\nDESIGNATOR\nD1\nSupplier Part\nC101\nManufacturer Part\nTVS_A\nFOOTPRINT\nP\nAdd into BOM\nyes\nConvert to PCB\nyes\nPeak\n"
        + power
        + "\n\n*\n]\n(\nSIG\nD1-1\n)\n(\nGND\nD1-2\n)\n"
    )


old, new = sample("20W"), sample("10W")
rule = {
    "code": "C101",
    "mpn": "TVS_A",
    "fields": {"Peak": "10W"},
    "source": "模拟手册 p.2",
    "conditions": "示例 8/20 μs",
}
expected = {"D1": {"Peak": ["20W", "10W"]}}
assert audit_ratings(old, new, [rule])["pending"] == 1
assert audit_ratings(new, new, [rule])["pending"] == 0
assert verify_scope(old, new, expected)["fields"] == 1
blocked = 0
for run in (
    lambda: audit_ratings(new, new, []),
    lambda: audit_ratings(old, new, [rule, rule]),
    lambda: audit_ratings(old, new, [{**rule, "conditions": ""}]),
    lambda: audit_ratings(new, new.replace("TVS_A", "TVS_B"), [rule]),
    lambda: verify_scope(old, new.replace("D1-2", "D1-3"), expected),
    lambda: verify_scope(old, new.replace("yes", "no"), expected),
    lambda: verify_scope(old, old, expected),
):
    try:
        run()
    except ValueError:
        blocked += 1
    else:
        raise AssertionError("未拦截")
print(json.dumps({"passed": True, "blocked": blocked}))
