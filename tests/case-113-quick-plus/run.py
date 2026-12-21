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


assert rows("T17", "match")[0] == [100, 102, 2, 1, 3.02, "未超出"]
assert rows("T18", "drift")[-1][2:] == [2.5, 0.5, 50, 40, "未超出"]
assert rows("T19", "current")[1][-1] == "方向不定"
assert rows("T20", "skew")[0][2] == 4 and rows("T20", "skew")[1][-1] == "未超出"
for v in range(-20, 21):
    row = calc("T19", readings_mv=[v])["current"]["rows"][0]
    sample = [
        (v / gain + offset) / res
        for gain in (9.8, 10.2)
        for res in (9.9, 10.1)
        for offset in (0.05, -0.05)
    ]
    assert math.isclose(row[2], min(sample)) and math.isclose(row[3], max(sample))
for e in range(-15, 16):
    limits = calc("T20", extra_ps={"RX": [max(e, 0), max(-e, 0)], "TX": [0, 0]})[
        "skew"
    ]["rows"][0]
    assert (limits[5] <= -0.5 <= limits[6]) == (limits[-1] == "未超出")
reject("T17", stock_tolerance_pct=[10])
reject("T18", initial_ms=-1)
reject("T19", gain_error_pct=100)
reject("T20", extra_ps={})
assert out == read_json(CASE / "实际输出/结果.json")
print(json.dumps({"passed": True, "tools": job["tools"]}))
