import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

import subprocess

import component_index as index
import controller

all_cases = [p.parent.name for p in (ROOT / "tests").glob("case-*/run.py")]
all_parts = index.plan(ROOT)
assert set(all_parts["cases"]) == set(all_cases)
assert len(set(index.components())) == len(all_parts["parts"]) == 100
assert not controller.coverage(all_cases)
for name in all_cases:
    assert controller.coverage([*all_cases, name + "-copy"])
assert controller.coverage([*all_cases, "case-0114-another"])
for row in all_parts["parts"]:
    assert (ROOT / row["source"]).is_file() and row["cases"]
    assert set(row["cases"]) <= set(all_cases)
    assert any(name.startswith("case-36-") for name in row["cases"])
    assert row["name"] and row["code"]
selection = ["M04", "S10", "G26", "T07", "MCP", "HTML"]
expected = index.plan(ROOT, selection)
assert expected["case_count"] == len(set(expected["cases"])) < len(all_cases)
assert all(
    any(n.startswith("case-" + prefix + "-") for n in expected["cases"])
    for prefix in ("04", "27", "94", "112", "54", "114")
)
cmd = [
    sys.executable,
    "-B",
    "-X",
    "utf8",
    str(ROOT / "src/checkup.py"),
    "--plan",
    "--parts",
]
assert json.loads(subprocess.check_output(cmd + selection, timeout=20)) == expected
for bad in (["S0"], ["M04", "M04"], ["--verify"], ["G01", "--report"]):
    p = subprocess.run(cmd + bad, capture_output=True, check=False, timeout=20)
    assert p.returncode == 2 and b"Traceback" not in p.stderr
print(
    json.dumps(
        {
            "passed": True,
            "parts": 100,
            "all_cases_mapped": True,
            "duplicates_blocked": True,
            "scope": selection,
        },
        ensure_ascii=False,
        indent=2,
    )
)
