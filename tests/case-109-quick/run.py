"""合成数据回归，独立检查计算值及异常边界。"""

import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from bench_quick import QUICK as registry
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
assert rows("T17", "match")[0][1] == 100 and rows("T17", "match")[1][1] == 118
assert rows("T18", "drift")[1] == [60, 50, 3, 0, 60, "未超出"]
assert calc("T18", clock_a_ppm=0, clock_b_ppm=0)["drift"]["rows"][0][4] is None
a, b, c = rows("T19", "current")
assert a[2] == -c[3] and a[3] == -c[2] and b[2] < 0 < b[3] and c[-1] == 10
assert rows("T20", "skew")[0] == ["RX", -0.5, -3, 0, 0.5, "未超出"]
assert rows("T20", "skew")[1][-1] == "时差超限"
reject("T17", stocked_ohm=[])
reject("T18", clock_b_ppm=-2)
reject("T19", tolerance_pct=100)
reject("T20", pairs_mm={"a": [1]})
assert results == read_json(CASE / "实际输出/结果.json")
print(json.dumps({"passed": True, "tested": list(results)}))
