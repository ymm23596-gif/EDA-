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


assert [x[-1] for x in rows("G23", "budget")] == [
    "未超出",
    "负载超限",
    "负载超限",
    "未超出",
]
assert rows("G24", "gaps")[0][2:] == [632, None, 0, 512, "整块不足"]
assert rows("G24", "gaps")[1][-1] == "可容纳"
assert (
    calc("G24", partitions={"full": {"offset_b": 0, "length_b": 4096}})["gaps"]["rows"][
        0
    ][-1]
    == "整块不足"
)
assert [v[0] for v in rows("G25", "pairs") if v[-1] == "侵入禁布区"] == ["U1", "C1"]
assert [x[1] for x in rows("G26", "plan")] == ["boot", "left", "right"]
assert sum(v[-1] == "覆盖" for v in calc("G26", mode="greedy")["matrix"]["rows"]) == 5
reject("G23", extra_windows_us=[500])
reject("G24", planned_b=0)
reject("G25", courtyard_mm={"typo": 1})
reject("G26", budget_s=0)
reject("G26", mode="auto")
from itertools import combinations

tasks = job["data"]["G26"]["tests"]
for sec in range(1, 11):
    for need in (1, 2):
        requirements = dict(job["data"]["G26"]["requirements"], b=need)
        result = calc("G26", requirements=requirements, budget_s=sec)

        def score(chosen, requirements=requirements):
            counts = [
                min(sum(k in tasks[t]["covers"] for t in chosen), n)
                for k, n in requirements.items()
            ]
            return (
                sum(x == n for x, n in zip(counts, requirements.values())),
                sum(counts),
                -sum(tasks[t]["seconds"] for t in chosen),
            )

        got = score([x[1] for x in result["plan"]["rows"]])
        assert got == max(
            score(c)
            for i in range(1, 5)
            for c in combinations(tasks, i)
            if "boot" in c and -score(c)[2] <= sec
        )
assert out == read_json(CASE / "实际输出/结果.json")
print(json.dumps({"passed": True, "tools": job["tools"]}))
