import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from grid_review import audit


def snap(pos, x=10):
    items = [
        ("DOCHEAD", None, {"docType": "SCH_PAGE", "uuid": "a"}),
        ("COMPONENT", "J", {"x": x, "y": -pos}),
        ("WIRE", "w", {}),
        (
            "LINE",
            "a",
            {"lineGroup": "w", "startX": x, "startY": -pos, "endX": 20, "endY": -pos},
        ),
    ]
    return "|\n".join(
        json.dumps({"type": k, "id": i}) + "||" + json.dumps(b) for k, i, b in items
    )


def check(y=10, pin_x=10, extra=False, start=10):
    before = {"J": [["1", "SIG", 10, 11, False]]}
    after = {"J": [["1", "SIG", pin_x, 10, False]]}
    if extra:
        before["U"] = [["A", "N", 15, 10, False]]
        after["U"] = before["U"]
    return audit(
        snap(11),
        snap(y, start),
        before,
        after,
        {"J": [10, 10], "w": [[20, 10, 10, 10]]},
    )


assert check()["attached"] == 1
for args in [
    (11, 10, False, 10),
    (10, 9, False, 10),
    (10, 10, True, 10),
    (10, 10, False, 11),
]:
    try:
        check(*args)
    except ValueError:
        continue
    raise AssertionError("不应放行")
print(json.dumps({"passed": True, "blocked": 4}))
