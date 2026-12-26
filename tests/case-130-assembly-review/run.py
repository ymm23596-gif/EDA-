import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from assembly_review import audit, devices


def item(ref, land, package, include="yes", code="C123"):
    fields = [
        "[",
        "DESIGNATOR",
        ref,
        "FOOTPRINT",
        land,
        "Supplier Part",
        code,
        "Supplier Footprint",
        package,
        "Add into BOM",
        include,
        "",
        "*",
        "]",
    ]
    return "\r\n".join(fields) + "\r\n"


s = (
    item("C1", "C0201", "0402")
    + item("C2", "C0402", "0402")
    + item("R1", "R0402", "0402", "no")
    + item("U1", "QFN", "QFN", code="")
)
r = audit(s, s)
assert not r["release"] and not r["cross_side"]
assert r["package_conflicts"][0]["ref"] == "C1"
assert r["mixed_land_patterns"] == {"C123": {"C0201": ["C1"], "C0402": ["C2"]}}
assert (
    r["excluded"] == ["R1"]
    and r["missing_codes"] == ["U1"]
    and r["unclassified"] == ["U1"]
)
assert audit(s, s.replace("C0201", "C0402"))["cross_side"] == [["C1", "FOOTPRINT"]]
for bad in [
    s + s,
    s[:-4],
    s.replace("C1", "\ufffd"),
    s.replace("FOOTPRINT", "DESIGNATOR"),
]:
    try:
        devices(bad)
    except ValueError:
        continue
    raise AssertionError
print(json.dumps({"passed": True, "conflicts": 1, "invalid": 4}))
