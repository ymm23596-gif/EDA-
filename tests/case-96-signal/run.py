"""合成数据，验证正常值与拒绝路径。"""

import json
import math
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from bench_signal import SIGNAL as tools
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


assert rows("G04", "series")[0][:3] == [100, 100, 200]
assert rows("G04", "best")[0][0] == "并联"
assert math.isclose(rows("G05", "high")[1][3], 45)
assert math.isclose(rows("G05", "low")[1][1], math.sqrt(0.5))
assert rows("G06", "buffer") == [[20000, -12000, 4]]
assert [v[1] for v in rows("G07", "encode")] == [0, 0, 128, 255]
assert rows("G08", "predict") == [[1.5, 4, "内插"], [3, 7, "外推"]]
reject("G04", values_ohm=[0])
reject("G05", r_ohm=-1)
reject("G06", seconds=True)
reject("G07", codes=[256])
reject("G08", samples=[[1, 2], [1, 3]])
print(json.dumps({"passed": True, "cases": list(data)}))
