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
    change(probe["data"]["supply"])
    try:
        run(probe)
    except ValueError:
        return
    raise AssertionError("错误输入未被拒绝")


a, b, c = results.values()
assert a["per_kit"] == {"C01": 5, "C02": 1}
assert b == {"max_kits": 3, "remaining": {"C01": 2, "C02": 5}, "bottlenecks": ["C01"]}
assert c["plan"]["C01"] == {
    "required": 30,
    "available": 17,
    "short": 13,
    "order": 20,
    "surplus": 7,
}
assert c["plan"]["C02"]["order"] == 0
rejected(lambda x: x["stock"].pop("C02"))
rejected(lambda x: x["stock"]["C01"].update(reserved=20))
rejected(lambda x: x["boards"]["主板"]["m23"]["bom"].pop("R1"))
rejected(lambda x: x["boards"]["灯板"].update(csv="位号,料号,不装\nR1,P,未知"))
rejected(lambda x: x["packs"]["C02"].update(multiple=False))
for qty in range(100):
    p = deepcopy(job)
    p["data"]["supply"]["stock"]["C01"]["on_hand"] = qty + 2
    got = run(p)["results"]
    assert got["T02"]["max_kits"] == max(k for k in range(9) if 5 * k <= qty)
    assert got["T03"]["plan"]["C01"]["order"] == next(
        i for i in range(50) if qty + i >= 30 and (not i or (i >= 15 and i % 10 == 0))
    )
print(json.dumps({"passed": True, "tools": job["tools"]}))
