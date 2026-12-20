import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import subprocess
from copy import deepcopy
from eco_review import compare
import task_mode
from model_tools import task_module

old = {
    "fingerprint": "v1",
    "data_kind": "fixture",
    "handoff": {
        "board": "A",
        "packages": {"R1": "0603", "U1": "SOP8", "D1": "0805", "J1": "THT"},
        "pin_nets": {
            "R1": {"1": "VIN", "2": "OUT"},
            "U1": {"1": "VIN", "2": None},
            "D1": {"1": "OUT", "2": "GND"},
            "J1": {"1": "GND"},
        },
    },
}
new = deepcopy(old)
new["fingerprint"] = "v2"
h = new["handoff"]
h["packages"]["R1"] = "0805"
h["pin_nets"]["R1"]["2"] = "SENSE"
h["pin_nets"]["U1"]["2"] = "SENSE"
h["pin_nets"]["U1"]["3"] = None
assert not compare(old, old)["review_refs"]
out = compare(old, new)
assert (
    out["review_refs"] == ["D1", "R1", "U1"]
    and len(out["pins"]) == 3
    and len(out["packages"]) == 1
)
assert out["nets_after"]["SENSE"] == ["R1.2", "U1.2"] and out["nets_after"]["OUT"] == [
    "D1.1"
]
with (
    TemporaryDirectory(dir=ROOT) as folder,
    patch.object(task_mode, "ROOT", Path(folder)),
):
    paths = []
    for row in (old, new):
        path = Path(folder) / (row["fingerprint"] + ".json")
        path.write_text(json.dumps(row), encoding="utf8")
        paths.append(path)
    assert (
        json.loads(
            subprocess.check_output(
                [sys.executable, "-B", "-X", "utf8", ROOT / "src/eco_review.py", *paths]
            )
        )
        == out
    )
    base = task_module("M04")
    task_mode.switch("on")
    assert base != task_module("M04")
    task_mode.switch("停止全自动模式")
    assert base == task_module("M04")
h["board"] = "B"
try:
    compare(old, new)
    raise AssertionError
except ValueError:
    pass
print(json.dumps(out, ensure_ascii=False))
