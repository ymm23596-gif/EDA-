"""增强选项的独立判据与异常路径。"""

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
saved = deepcopy(job)
report = run(job)
assert saved == job
r = report["results"]
assert render(report, NAMES).count("<section id=") == len(r)


def calc(key, **change):
    task = deepcopy(job)
    task["data"][key].update(change)
    return run(task)["results"]


def reject(key, **change):
    try:
        calc(key, **change)
    except ValueError:
        return
    raise AssertionError(key)


def rows(key, op):
    return r[key][op]["rows"]


a, b, c = r.values()
assert (
    a["T01"]["per_kit"]["C01"] == 6
    and a["T02"]["max_kits"] == 2
    and a["T03"]["plan"]["C01"]["short"] == 19
)
assert (
    len(b["T04"]["matches"]) == 3 and not b["T05"]["found"] and b["T06"]["covered"] == 1
)
assert c["T07"]["VDD_V"]["median"] == 3.3 and math.isclose(
    c["T07"]["VDD_V"]["mad"], 0.1
)
assert (
    c["T08"]["comparisons"][2]["attempts"] == [1, 3]
    and c["T08"]["comparisons"][2]["status"] == "范围内"
)
reject("supply", spares_per_kit={"C01": -1})
reject("trace", blocked=["U1.1"])
reject("trace", query={"pins": ["U1.3", "missing"]})
reject("lab", robust="false")
reject("lab", drift_basis="bad")
assert report == read_json(CASE / "实际输出/结果.json")
print(json.dumps({"passed": True, "tools": job["tools"]}))
