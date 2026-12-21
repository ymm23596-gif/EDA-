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


assert rows("G04", "best")[0][-1] == "满足"
assert rows("G05", "corner")[0][2] < 1592 < rows("G05", "corner")[0][3]
assert rows("G06", "buffer")[0][-2] == 41206
assert rows("G07", "encode")[1][1] == 128
assert rows("G08", "residual")[1][-1] == "超限"
reject("G04", max_error_pct=-1)
reject("G05", tolerances_pct=[1, 100])
reject("G06", pause_ms=10001)
reject("G07", lower_v=2.56)
reject("G08", max_residual=-1)
for hz in [5, 7, 11]:
    for pause in [0, 130, 430, 1000]:
        for rate in [0, 40, 110, 150]:
            got = calc("G06", rate_hz=hz, seconds=1, pause_ms=pause, link_bytes_s=rate)[
                "buffer"
            ]["rows"][0][-2]
            assert got == max(
                10,
                max(
                    (i + 1) * 10 - rate * max(0, i * 1000 - hz * pause) // (1000 * hz)
                    for i in range(hz)
                ),
            )
assert out == read_json(CASE / "实际输出/结果.json")
print(json.dumps({"passed": True, "tools": job["tools"]}))
