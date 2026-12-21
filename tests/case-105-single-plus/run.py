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


assert rows("T10", "decode")[2][-2:] == [4653, 4747]
assert rows("T11", "decode")[0][-2:] == [90000, 110000]
assert rows("T12", "expand")[0][1] == 3 and "R02" not in rows("T12", "expand")[0][2]
assert [e[-2] for e in rows("T13", "convert")] == [-0.2, 0.1, 0.1]
assert rows("T14", "extract")[0][-1] == -3
assert rows("T15", "interpret")[0][-1] == "-128"
assert math.isclose(rows("T16", "ratios")[-1][-1], 2)
reject("T10", tolerance_pct=101)
reject("T11", tolerance_pct=-1)
reject("T12", exclude=["R9"])
reject("T13", grid_mm=0)
reject("T14", signed=["unknown"])
reject("T15", offset=3, length=2)
reject("T16", input_v=-1)
for value in range(256):
    got = calc("T14", fields={"mode": [0, 7]}, value=value)["extract"]["rows"][0][-1]
    assert got == int.from_bytes(bytes([value]), "big", signed=True)
assert out == read_json(CASE / "实际输出/结果.json")
print(json.dumps({"passed": True, "tools": job["tools"]}))
