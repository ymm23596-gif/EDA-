"""合成数据回归，独立检查计算值及异常边界。"""

import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from bench_electric import ELECTRIC as registry
from controller import read_json

data = read_json(CASE / "input.json")["data"]


def calc(code, **changes):
    value = deepcopy(data[code])
    value.update(changes)
    return registry[code][1](value)


def reject(code, **changes):
    try:
        calc(code, **changes)
    except ValueError:
        return
    raise AssertionError(code)


results = {k: calc(k) for k in data}


def rows(key, op):
    return results[key][op]["rows"]


for code, r in results.items():
    assert list(r) == registry[code][2].split()
    reject(code, unexpected=1)
assert rows("G19", "levels")[1][3:] == [0.2, "电平不足"]
assert rows("G19", "drive")[0][-2:] == [-0.1, "驱动不足"]
assert rows("G20", "budget")[0] == [50, 100, 200, -50, "压降超限"]
assert rows("G20", "scale")[0] == [1, 2]
assert rows("G21", "droop")[0][3] == 210 and rows("G21", "droop")[1][-1] == "未超出"
assert rows("G21", "hold")[2][-1] is None
assert rows("G22", "gaps")[1][-1] == "码窗重叠" and rows("G22", "split")[1][-1] is None
assert calc("G20", current_a=1)["budget"]["rows"][0][-1] == "未超出"
for bits in range(2, 13):
    raw = calc("G22", bits=bits, error_codes=0, tolerance_pct=0)["bands"]["rows"]
    assert raw[1][1:] == [2 ** (bits - 1)] * 3 and raw[-1][1] == 2**bits - 1
reject("G19", vol_max_v=3)
reject("G20", current_a=True)
reject("G21", step_a=0)
reject("G22", keys_ohm={"a": None, "b": None})
assert results == read_json(CASE / "实际输出/结果.json")
print(json.dumps({"passed": True, "tested": list(results)}))
