"""合成数据回归。"""

import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from workbench import run

job = read_json(CASE / "input.json")
report = run(job)
results = report["results"]
assert report == read_json(CASE / "实际输出/结果.json")
for name, result in results.items():
    assert run(dict(job, tools=[name]))["results"] == {name: result}


def rejected(change):
    probe = deepcopy(job)
    change(probe["data"]["lab"])
    try:
        run(probe)
    except ValueError:
        return
    raise AssertionError("错误输入未被拒绝")


a, b, c = results.values()
assert a["VDD_V"]["min_margin"] == -0.1 and a["VDD_V"]["worst_units"] == ["B"]
assert a["idle_mA"]["mean"] == 9.5 and a["idle_mA"]["missing"] == 2
assert b["unpaired"] == ["B", "C", "D"]
assert [e["status"] for e in b["comparisons"]] == ["超限", "缺读数", "超限", "缺读数"]
assert [(r["serial"], r["reason"]) for r in c["tasks"]] == [
    ("B", "超限复测"),
    ("D", "补测"),
    ("C", "未测"),
    ("C", "未测"),
    ("A", "恢复待复核"),
    ("A", "恢复待复核"),
]
p = deepcopy(job)
p["data"]["lab"]["thresholds"]["VDD_V"] = 0.2
assert run(p)["results"]["T08"]["comparisons"][0]["status"] == "范围内"
p["data"]["lab"]["m25"]["records"] = []
r = run(p)["results"]
assert r["T07"]["VDD_V"]["mean"] is None and len(r["T09"]["tasks"]) == 8
rejected(lambda x: x["thresholds"].update(VDD_V=-1))
rejected(lambda x: x["m25"]["records"].pop(3))
rejected(lambda x: x["m25"]["records"][0]["values"].update(VDD_V=True))
print(json.dumps({"passed": True, "tools": job["tools"]}))
