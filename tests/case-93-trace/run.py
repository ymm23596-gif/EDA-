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
    change(probe["data"]["trace"])
    try:
        run(probe)
    except ValueError:
        return
    raise AssertionError("错误输入未被拒绝")


nc = run(
    {
        "revision": "NC",
        "tools": ["T04"],
        "data": {"trace": {"pins": {"U1.1": None}, "query": {"ref": "U1"}}},
    }
)
assert nc["results"]["T04"] == {"matches": {"U1.1": None}, "members": {}}
a, b, c = results.values()
assert a["matches"]["U1.3"] is None and a["members"]["GND"] == ["D1.K", "TP1.1", "U1.2"]
assert b["found"] and [h["via"] for h in b["hops"]] == [
    ["J1.1", "J1.2"],
    ["J2.1", "J2.2"],
]
assert (
    c["covered"] == 2 and c["unknown_nets"] == ["VREF"] and c["inaccessible"] == ["OUT"]
)


def try_trace(**kw):
    task = deepcopy(job)
    task["data"]["trace"].update(**kw)
    return run(task)["results"]


assert not try_trace(links=[])["T05"]["found"]
assert not try_trace(ends=["U1.1", "U1.2"])["T05"]["found"]
assert try_trace(ends=["J1.1", "U1.1"])["T05"]["found"]
assert (
    len(
        try_trace(links=job["data"]["trace"]["links"] + [["U1.1", "D1.A"]])["T05"][
            "hops"
        ]
    )
    == 1
)
assert try_trace(accessible=[])["T06"]["covered"] == 0
assert try_trace(query={"pin": "U1.3"})["T04"]["members"] == {}
assert len(try_trace(query={"net": "OUT"})["T04"]["matches"]) == 2
rejected(lambda x: x.update(accessible=["U1.3"]))
rejected(lambda x: x.update(ends=["U1.1", "U1.3"]))
rejected(lambda x: x["links"].append(["J1.2", "J1.1"]))
rejected(lambda x: x.update(query={"net": "out"}))
print(json.dumps({"passed": True, "tools": job["tools"]}))
