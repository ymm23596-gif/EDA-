"""合成数据，验证正常值与拒绝路径。"""

import json
import math
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from bench_spatial import SPATIAL as tools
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


assert math.isclose(rows("G09", "measure")[0][2], math.sqrt(2))
assert rows("G09", "pulses") == [[1, 3, 2]] and len(rows("G09", "edges")) == 3
assert rows("G10", "map") == [["U1", 3, 2], ["R1", -1, 4]]
assert rows("G11", "grid") == [[0, 3, 3, 9], [90, 5, 1, 5]]
assert len(rows("G12", "conflicts")) == 1
assert calc("G12", clearance_mm=0.2)["conflicts"]["rows"] == []
assert rows("G13", "orientation") == [["正序", 4], ["逆序", 0]]
reject("G09", samples=[[0, 1], [0, 2]])
reject("G10", rotation_deg=45)
reject("G11", gap_mm=-1)
reject("G12", diameters_mm={})
reject("G13", observed=["GND"])
print(json.dumps({"passed": True, "cases": list(data)}))
