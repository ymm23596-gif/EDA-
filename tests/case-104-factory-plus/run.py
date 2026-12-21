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


assert len(rows("G14", "collision")) == 2 and rows("G14", "free")[1][-1] == "指定禁用"
assert rows("G15", "usage")[0][:2] == [1, 1]
assert dict(rows("G16", "extra")) == {"L": 1, "R": 2}
assert rows("G17", "timeline")[0][2] == 3 and rows("G17", "span")[0][1] == 18
assert [p[-1] for p in rows("G18", "pareto")] == ["优先", "其余"]
assert (
    calc(
        "G18",
        events=[{"serial": "A", "code": "A"}, {"serial": "B", "code": "B"}],
        target_pct=40,
    )["pareto"]["rows"][1][-1]
    == "优先"
)
for rem in range(1, 1001, 17):
    got = calc("G15", remnants_mm=[rem])
    _, count, loss, left, existing = got["usage"]["rows"][0]
    assert 1000 * count + existing == 1986 + loss + left
reject("G14", excluded=[128])
reject("G15", remnants_mm=[-1])
reject("G16", no_reuse=["none"])
reject("G17", setup_s=False)
reject("G18", target_pct=101)
assert out == read_json(CASE / "实际输出/结果.json")
print(json.dumps({"passed": True, "tools": job["tools"]}))
