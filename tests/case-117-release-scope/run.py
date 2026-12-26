import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

import m05
import m09_scope
import m10
import m11
import m14
import workflow
from controller import read_json

r = m11.fixture()["drc_review"]
assert m10.eligible(r)
for key in r["checks"]:
    bad = deepcopy(r)
    del bad["checks"][key]
    assert not m10.eligible(bad)
bad = deepcopy(r)
bad["checks"]["1.1"]["status"] = "na"
assert not m10.eligible(bad)
assert not m10.eligible(dict(r, erc=dict(r["erc"], errors=False)))
light = dict(
    r,
    checks={k: v for k, v in r["checks"].items() if k in m09_scope.keys("L1")},
    rigor_level="L1",
)
assert m10.eligible(light) and not m09_scope.complete(light, "L2")
sch = read_json(next(CASE.parent.glob("case-05-*/m04.json")))
assert m05.prerequisites(sch, {}) is None
assert m05.prerequisites(dict(sch, issues=["缺图"]), {})
assert m05.prerequisites(dict(sch, erc=dict(sch["erc"], warnings=1)), {})
risk = {"review_ready": True, "issues": [{"level": "风险"}]}
assert not workflow.blocking(6, risk) and workflow.blocking(7, risk)
assert m14.checked(risk) == risk
try:
    m14.checked({"review_ready": True, "issues": ["缺证据"]})
except ValueError:
    pass
else:
    raise AssertionError
print(
    json.dumps(
        {
            "passed": True,
            "missing_blocked": len(r["checks"]),
            "L1": len(light["checks"]),
            "workflow_risk_kept": True,
        }
    )
)
