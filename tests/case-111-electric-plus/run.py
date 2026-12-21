"""增强参数正常与拒绝路径。"""

import json
import math
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from bench_report import render
from controller import read_json
from workbench import NAMES, run

job = read_json(CASE / "input.json")
out = run(job)
r = out["results"]
assert render(out, NAMES).count("<section id=") == len(r)


def calc(key, **change):
    task = deepcopy(job)
    task["data"][key].update(change)
    task["tools"] = [key]
    return run(task)["results"][key]


def reject(key, **change):
    try:
        calc(key, **change)
    except ValueError:
        return
    raise AssertionError(key)


def rows(k, op):
    return r[k][op]["rows"]


assert rows("G19", "levels")[1][3] == -0.05
assert rows("G20", "scale")[0][1] is None
assert rows("G20", "budget")[0][-1] == "固定压降耗尽预算"
assert math.isclose(
    calc("G20", fixed_mohm=5)["scale"]["rows"][0][1], 100 / (0.9 * 0.95 * 40)
)
assert rows("G21", "bank")[0][4:] == [3, 2, "需增配"]
assert rows("G21", "bank")[2][4] == 2
for budget in range(11, 300):
    got = calc("G21", allowed_mv=budget)["bank"]["rows"][0][4]
    assert got == next(i for i in range(1, 211) if 210 <= i * (budget - 10))
assert rows("G22", "bands")[0][3] > 2
guarded = calc(
    "G22",
    keys_ohm={"a": 0, "b": 10},
    guard_codes=2,
    contact_ohm=0,
    tolerance_pct=0,
    error_codes=0,
)
assert (
    guarded["gaps"]["rows"][0][-1] == "保护码不足"
    and guarded["split"]["rows"][0][2] is None
)
reject("G19", reserve_mv=-1)
reject("G20", width_loss_pct=100)
reject("G21", residual_mv=100)
reject("G22", guard_codes=-1)
assert out == read_json(CASE / "实际输出/结果.json")
print(json.dumps({"passed": True, "tools": job["tools"]}))
