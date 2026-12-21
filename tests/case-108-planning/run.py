"""合成数据回归，独立检查计算值及异常边界。"""

import json
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from bench_planning import PLANNING as registry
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
assert rows("G23", "budget") == [
    ["平均折算", 320, 400, 80, "未超出"],
    ["窗口突发", 640, 400, -240, "负载超限"],
]
assert calc("G23", window_us=1000)["burst"]["rows"][0][1] == 1
assert rows("G24", "conflicts") == [["loader", "config", 0, 1, "共享擦除块"]]
assert rows("G24", "gaps") == [[3072, 3584, 512]]
assert len(rows("G25", "pairs")) == 3
assert not any(set(t[:2]) == {"U1", "U2"} for t in rows("G25", "pairs"))
assert rows("G25", "edge")[-1][-1] == "越界"
assert rows("G26", "matrix")[-1][-1] == "当前方案未覆盖"
assert calc("G26", budget_s=10)["matrix"]["rows"][-1][-1] == "覆盖"
assert calc("G26", budget_s=0)["plan"]["rows"] == []
for a in range(1, 13):
    for b in range(12):
        layout = calc(
            "G24",
            capacity_b=16,
            erase_b=4,
            partitions={
                "a": {"offset_b": 0, "length_b": a},
                "b": {"offset_b": b, "length_b": 4},
            },
        )
        left = set(range(a))
        right = set(range(b, b + 4))
        assert sum(x[-1] for x in layout["gaps"]["rows"]) == 16 - len(left | right)
        conflict = layout["conflicts"]["rows"]
        shared = {k // 4 for k in left} & {k // 4 for k in right}
        assert bool(conflict) == bool(shared)
        if shared:
            assert conflict[0][2:4] == [len(left & right), len(shared)]
reject("G23", bitrate_bps=0)
reject("G24", erase_b=5000)
reject("G25", items={})
reject("G26", requirements={"other": 1})
assert results == read_json(CASE / "实际输出/结果.json")
print(json.dumps({"passed": True, "tested": list(results)}))
