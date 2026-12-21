"""合成数据，验证正常值与拒绝路径。"""

import json
import math
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from bench_single import SINGLE as tools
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


assert [r[1] for r in rows("T10", "decode")] == [0, 0.47, 4700, 1e6]
assert rows("T11", "decode")[0][2] == 100
assert rows("T12", "expand")[0][2] == "R01, R02, R03, R04"
assert rows("T13", "convert")[2][1] == 2.54
assert rows("T14", "extract")[0][-1] == 5
assert rows("T15", "interpret")[0][-1] == "-128"
assert math.isclose(rows("T16", "ratios")[-1][2], 100)
reject("T10", marks=["4m7"])
reject("T11", codes=["108"])
reject("T12", ranges=["R2-R3", "r3"])
reject("T12", ranges=["R1-R999999"])
reject("T13", unit="m")
reject("T14", fields={"a": [0, 2], "b": [2, 5]})
reject("T15", hex_bytes="AA F")
reject("T16", db=[True])
print(json.dumps({"passed": True, "cases": list(data)}))
