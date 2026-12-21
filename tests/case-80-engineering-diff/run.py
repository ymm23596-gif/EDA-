"""跨版本对照、范围退化、精度与离线导出。"""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from controller import read_json
from eda_mcp import call, schemas
from engineering import review
from engineering_report import render

job = read_json(CASE / "input.json")
original = deepcopy(job)
report = review(job)
assert report == call("eda_engineering", job) and original == job
schema = next(x for x in schemas() if x["name"] == "eda_engineering")["inputSchema"]
assert "baseline" in schema["properties"] and "baseline" not in schema["required"]
assert not report["ok"]
delta = report["comparison"]
assert not delta["omissions"]
assert (
    delta["checks"]["S17"]["before"] is False
    and delta["checks"]["S17"]["after"] is True
)
assert delta["checks"]["S19"]["metrics"]["peak_input_mw"]["delta"] == 10
assert delta["checks"]["S19"]["after"] is False
assert "M26" in report["results"]
fixed = deepcopy(job)
fixed["checks"]["S19"]["states"][0]["load_mw"] = 75
assert review(fixed)["ok"]
dropped = deepcopy(fixed)
del dropped["checks"]["S16"], dropped["checks"]["M26"]["requirements"]["REQ-S16"]
missing = review(dropped)
assert not missing["ok"] and len(missing["comparison"]["omissions"]) == 2
assert "未执行" in render(missing)
bad = deepcopy(job)
bad["baseline"]["results"] = {"S19": {"ok": True}}
try:
    review(bad)
except ValueError:
    pass
else:
    raise AssertionError("不能接受外部通过标记")
unsafe = deepcopy(job)
unsafe["revision"] = "<img src=x onerror=alert(1)>"
text = render(review(unsafe))
assert "&lt;img" in text and "<img" not in text and "<script" not in text
assert "default-src 'none'" in text


def cli(data, *args):
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "src/engineering.py"), *args],
        input=json.dumps(data).encode(),
        capture_output=True,
        timeout=15,
        check=False,
    )


html = cli(job, "--html")
assert html.returncode == 1 and html.stdout.decode("utf8") == render(report)
assert cli(bad).returncode == 2
assert cli(fixed).returncode == 0

# 独立枚举实际硬件分频范围，覆盖误差临界值、无解及边界分频。
tested = 0
for clock in (32768, 1000000, 16160000, 48000000):
    for baud in (9600, 115200, 1000000):
        for ppm in (0, 100, 10000):
            for limit in (0, 1, 3, 100):
                spec = {
                    "clock_hz": clock,
                    "oversample": 16,
                    "divisors": [1, 80],
                    "peer_baud": baud,
                    "local_ppm": ppm,
                    "peer_ppm": ppm,
                    "limit_pct": limit,
                }
                row = review({"revision": "grid", "checks": {"S16": spec}})["results"][
                    "S16"
                ]
                possible = []
                errors = []
                for n in range(1, 81):
                    rate = clock / (16 * n)
                    err = max(
                        abs(
                            rate * (1 + i * ppm / 1e6) / (baud * (1 + j * ppm / 1e6))
                            - 1
                        )
                        * 100
                        for i in (-1, 1)
                        for j in (-1, 1)
                    )
                    errors.append(err)
                    if err <= limit + 1e-10:
                        possible.append(n)
                vals = row["values"]
                assert abs(min(errors) - vals["worst_pct"]) < 1e-9
                assert vals["feasible_divisors"] == (
                    [min(possible), max(possible)] if possible else None
                )
                tested += 1
print(
    json.dumps(
        {
            "recomputed": len(report["results"]),
            "scope_loss_detected": True,
            "offline_html_checked": True,
            "uart_scenarios": tested,
            "divisors_per_scenario": 80,
            "cli_codes": [0, 1, 2],
        }
    )
)
