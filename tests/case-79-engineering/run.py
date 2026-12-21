import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

import controller
import eda_mcp
import engineering
import m11
import m12

checks = {}
for code, number in controller.EXTENSIONS.items():
    src = next((ROOT / "tests").glob(f"case-{number}-{code.lower()}-*/input.json"))
    checks[code] = controller.read_json(src)["checks"][code]
assert (
    len(checks) == 14 and len(controller.MODULES) == 26 and len(controller.PACKS) == 20
)
reqs = {"REQ-" + c: [c] for c in checks if c != "M26"}
checks["M26"] = {"requirements": reqs}
job = {"revision": "demo-r1", "checks": checks}
copy = deepcopy(job)
report = eda_mcp.call("eda_engineering", job)
assert job == copy and report["ok"] and report == engineering.review(job)
assert report["results"]["M26"]["values"]["covered_pct"] == 100


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("应当阻断")


reject(lambda: engineering.review(dict(job, checks={"../../m11": {}})))
reject(
    lambda: engineering.review(
        dict(job, checks={"M26": {"requirements": {"REQ-1": ["M26"]}}})
    )
)
reject(lambda: engineering.review(dict(job, revision=True)))
reject(lambda: engineering.review(dict(job, checks={})))
state = m11.fixture()
manifest = m12.released(state, True)
record = controller.read_json(ROOT / "tests/case-12-m12-closeout/request.json")
record["engineering"] = job
job["revision"] = manifest["version"]
reject(lambda: m12.report(state, record, manifest))
del checks["M24"], reqs["REQ-M24"]
out = m12.report(state, record, manifest)
assert "需求覆盖率 100%" in out["report"]
assert (
    out["evolution"]["engineering"]["input_sha256"]
    == engineering.review(job)["input_sha256"]
)
job["revision"] = "old"
reject(lambda: m12.report(state, record, manifest))
job["revision"] = manifest["version"]
checks["S15"]["bus_max_pf"] = 900
reject(lambda: m12.report(state, record, manifest))
print(
    json.dumps(
        {
            "all_checks": sorted(report["results"]),
            "model_readonly": True,
            "closeout_version_guard": True,
            "failed_check_blocked": True,
            "coverage_pct": 100,
        }
    )
)
