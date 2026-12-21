"""增强参数正常与拒绝路径。"""

import json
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


assert rows("G09", "pulses") == [[1, 4, 3]]
assert rows("G10", "edge")[0][1] == -1
assert rows("G11", "yield")[0][3] == 7
assert rows("G12", "edge")[0][2] == "满足" and len(rows("G12", "conflicts")) == 1
assert rows("G13", "lookup")[0][2] == "C1"
reject("G09", fall_threshold=1.5)
reject("G10", bodies_mm={})
reject("G11", mixed=1)
reject("G12", edge_mm=-1)
reject("G13", pin_labels=["1", "1"])
for w in range(3, 16):
    for h in range(3, 16):
        plans = calc("G11", sheet_mm=[w, h])["yield"]["rows"]
        for direction, i, j, count, _ in plans:
            span, depth, x, y = (w, h, 4, 3) if direction == "横排" else (h, w, 3, 4)
            assert i * y + j * x <= depth
            assert count == max(
                a * (span // x) + b * (span // y)
                for a in range(depth + 1)
                for b in range(depth + 1)
                if a * y + b * x <= depth
            )
assert out == read_json(CASE / "实际输出/结果.json")
print(json.dumps({"passed": True, "tools": job["tools"]}))
