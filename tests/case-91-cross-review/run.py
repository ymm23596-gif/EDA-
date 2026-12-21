"""跨模块复核、反例及独立 PWM 全枚举。"""

import json
import sys
from copy import deepcopy
from itertools import product
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from controller import read_json
from eda_mcp import call
from engineering import closeout, review
from engineering_report import render

job = read_json(CASE / "input.json")
out = review(job)
assert out["ok"] and out == call("eda_engineering", job)
delta = out["comparison"]["checks"]
assert delta["S21"]["before"] and not delta["S22"]["before"]
assert "S21" in delta["S22"]["before_issues"][0] and "对照版异常记录" in render(out)
assert all(delta[k]["after"] for k in delta)
manifest = {"version": job["revision"], "S12": {"variant": "demo-basic"}}
assert closeout(job, {}, manifest)["covered_pct"] == 100


def block(payload, details):
    try:
        closeout(payload, {}, details)
    except ValueError:
        return
    raise AssertionError("跨版检查失败")


block(job, dict(manifest, S12={"variant": "wrong"}))
z = deepcopy(job)
del z["checks"]["M23"]
z["checks"]["M26"]["requirements"]["REQ-02"].remove("M23")
del z["baseline"]
block(z, dict(manifest, S12={"variant": "wrong"}))
for code, key in [("M27", "protected"), ("S22", "feed_branch"), ("S23", "from_ldo")]:
    z = deepcopy(job)
    del z["checks"][code][key]
    result = review(z)
    assert not result["ok"] and result["comparison"]["omissions"]
    block(z, manifest)
z = deepcopy(job)
z["checks"]["S22"]["load_ma"] = 1
assert not review(z)["results"]["S23"]["ok"]
z = deepcopy(job)
z["checks"]["M25"]["expected"].append("A03")
assert not review(z)["results"]["M28"]["ok"]

# 对小范围逐个尝试分频、周期、比较值。交叉相乘以独立验证临界比较。
runs = 0
for clock, ppm, (f0, f1), (a, b) in product(
    (4800, 5000, 8000, 12345),
    (0, 5000, 20000),
    ((100, 250), (200, 200)),
    ((0, 0), (20, 30), (50, 50), (100, 100)),
):
    divs = [1, 2, 4, 7]
    data = {
        "clock_hz": clock,
        "clock_ppm": ppm,
        "divisor": 1,
        "period_ticks": 20,
        "high_ticks": 5,
        "frequency_hz": [f0, f1],
        "duty_pct": [a, b],
        "min_ticks": 3,
        "search": {"max_ticks": 40, "divisors": divs},
    }
    got = review({"revision": "grid", "checks": {"S27": data}})["results"]["S27"][
        "values"
    ]["candidates"]
    expected = []
    for div in divs:
        for ticks in range(40, 2, -1):
            if not (
                clock * (1000000 - ppm) >= f0 * div * ticks * 1000000
                and clock * (1000000 + ppm) <= f1 * div * ticks * 1000000
            ):
                continue
            valid = [h for h in range(ticks + 1) if a * ticks <= 100 * h <= b * ticks]
            if valid:
                expected.append(
                    {
                        "divisor": div,
                        "period_ticks": ticks,
                        "high_ticks_range": [min(valid), max(valid)],
                    }
                )
                break
    assert got == sorted(expected, key=lambda x: -x["period_ticks"])
    runs += 1
print(
    json.dumps(
        {
            "synthetic": True,
            "checks": len(delta),
            "coverage_pct": out["results"]["M26"]["values"]["covered_pct"],
            "omissions_blocked": True,
            "pwm_grids": runs,
            "linked_power_and_lots": True,
        }
    )
)
