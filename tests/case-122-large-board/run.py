import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from unittest.mock import patch

import client_audit as audit
from native_checks import checked_board, net_relations
from review_html import render


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("缺失阻断")


p = {
    "id": "A",
    "pages": [{"uuid": str(i), "parentSchematicUuid": "s"} for i in range(42)],
    "boards": [{"uuid": "B", "parentProjectUuid": "A"}],
}
with (
    patch.object(audit, "invoke", side_effect=[{"pending": "A"}] * 25 + [p]),
    patch.object(audit.time, "sleep"),
):
    assert audit.tree("k") == p
with (
    patch.object(audit, "invoke", side_effect=[{"pending": "B"}, p]),
    patch.object(audit.time, "sleep"),
):
    reject(lambda: audit.tree("k"))
with (
    patch.object(audit, "invoke", return_value={"pending": "A"}),
    patch.object(audit.time, "monotonic", side_effect=[0, 1, 181]),
):
    reject(lambda: audit.tree("k"))
a = {"J1": {"1": "Rail", "2": "Rail", "3": "A", "4": "B", "5": "AA", "6": "NC1"}}
b = {"J1": {"1": "RAIL", "2": "Rail", "3": "A", "4": "A", "5": "BB", "7": "NC1"}}
board = {"pins": b, "issues": {}, "routes": {"RAIL": {}, "rail": {}, "BB": {}}}
out = checked_board(board, a, [], [], 0, stable=True)
e = out["issues"]
assert (
    not out["clear"]
    and e["splits"] == {"Rail": {"Rail": 1, "RAIL": 1}}
    and e["merges"] == {"A": {"A": 1, "B": 1}}
)
assert len(e["case_variants"]) == 1 and len(e["case_variants"][0]) == 3
assert any(
    x["name"] == "rail" and x["routed"] and x["pcb"] == 0 for x in e["case_variants"][0]
)
assert len(e["net_differences"]) == 5
assert not any(net_relations(a, a).values())
assert not any(net_relations({"X": {"1": "A"}}, {"X": {"1": "B"}}).values())
assert not checked_board(
    {"pins": a, "issues": {}, "routes": {"RAIL": {}}}, a, [], [], 0, stable=True
)["clear"]
page = render({"issues": e})
assert "case_variants" in page and "innerHTML" not in page
print(
    json.dumps(
        {
            "passed": True,
            "delayed_polls": 25,
            "pages": 42,
            "splits": 1,
            "merges": 1,
            "case_variants": 1,
            "switched_blocked": True,
            "timeout_blocked": True,
        }
    )
)
