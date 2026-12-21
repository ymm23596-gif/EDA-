"""合成数据，验证正常值与拒绝路径。"""

import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from bench_factory import FACTORY as tools
from controller import read_json

data = read_json(CASE / "input.json")["data"]


def calc(k, **updates):
    payload = deepcopy(data[k])
    payload.update(updates)
    return tools[k][1](payload)


def reject(k, **changes):
    try:
        calc(k, **changes)
    except ValueError:
        return
    raise AssertionError(k)


results = {k: calc(k) for k in data}
assert results == read_json(CASE / "实际输出/结果.json")
for k, row in results.items():
    assert list(row) == tools[k][2].split()
    reject(k, unexpected=0)


def rows(k, op):
    return results[k][op]["rows"]


assert rows("G14", "collision") == [[60, "U1 / U2"]]
assert rows("G14", "bytes")[0][2:] == ["0x78", "0x79"]
assert rows("G15", "usage")[0][:4] == [2, 2, 8, 6]
assert rows("G16", "extra") == [["R", 1]] and len(rows("G16", "reuse")) == 2
assert rows("G17", "span")[0][:3] == [12, 12, -1]
assert rows("G18", "rate") == [[4, 2, 50]]
assert calc("G18", events=[])["pareto"]["rows"] == []
reject("G14", devices={"U1": 128})
reject("G15", lengths_mm=[999])
reject("G16", before={" ": 1})
reject("G17", stations=0)
reject("G18", serials=["A"])
for kerf in range(30):
    plan = calc("G15", kerf_mm=kerf)
    lower, count, waste, remain, _ = plan["usage"]["rows"][0]
    assert lower <= count and 1986 + waste + remain == 1000 * count
    assert min(r[1] for r in plan["scraps"]["rows"]) >= 0
print(json.dumps({"passed": True, "cases": list(data)}))
