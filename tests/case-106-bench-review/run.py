"""增强参数跨工具回归、诊断一致性及旧编号兼容。"""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from bench_report import attention, render
from controller import read_json
from eda_mcp import call, schemas
from workbench import CHILDREN, GROUPS, NAMES, OPTIONAL, ORIGINAL, STANDALONE, run

job = read_json(CASE / "input.json")
before = deepcopy(job)
report = run(job)
assert report == call("eda_workbench", job) and job == before
legacy_groups = {f"G{i:02d}" for i in range(1, 19)}
legacy_single = {f"T{i:02d}" for i in (1, 4, 7, *range(10, 17))}
assert legacy_groups <= report["results"].keys() and legacy_groups <= GROUPS.keys()
assert legacy_single <= STANDALONE.keys() and job["data"].keys() <= OPTIONAL.keys()
props = next(t for t in schemas() if t["name"] == "eda_workbench")["inputSchema"][
    "properties"
]["data"]["properties"]
for src in job["data"]:
    spec=OPTIONAL[src]
    for item in spec.split():
        field, kind = item.split(":")
        assert (
            field in job["data"][src]
            and props[src]["properties"][field]["type"] == kind
        )
        assert field not in props[src].get("required", [])
for n in range(101, 106):
    d = next(CASE.parent.glob(f"case-{n}-*"))
    other = read_json(d / "实际输出/结果.json")["results"]
    assert all(report["results"][k] == v for k, v in other.items())

for parent in legacy_groups:
    codes = CHILDREN[parent]
    full = report["results"][parent]
    individual = run(dict(job, tools=codes))["results"]
    if parent in ORIGINAL:
        assert full == individual
    else:
        assert all(
            v == {k.split(".")[1]: full[k.split(".")[1]]} for k, v in individual.items()
        )
for k in legacy_single:
    assert call("eda_workbench", dict(job, tools=[k])) == run(dict(job, tools=[k]))
summary = attention(report)
assert summary == read_json(CASE / "实际输出/结果.json")
assert summary["count"] == len(summary["items"]) == 45
assert {"G06.buffer", "G17.span", "T05", "T06", "T09"} <= {
    t["source"] for t in summary["items"]
}
assert render(report, NAMES).count('class="attention"') == summary["count"]
probe = deepcopy(job)
probe["tools"] = ["G13.pins"]
probe["data"]["G13"] = {
    "expected": ["超限"],
    "observed": ["超限"],
    "pin_labels": ["<script>"],
}
assert attention(run(probe))["count"] == 0
assert "&lt;script&gt;" in render(run(probe), NAMES)
assert (
    json.loads(
        subprocess.check_output(
            [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                str(ROOT / "src/workbench.py"),
                str(CASE / "input.json"),
                "--attention",
            ],
            timeout=20,
        )
    )
    == summary
)
print(
    json.dumps(
        {
            "passed": True,
            "review_rows": summary["count"],
            "groups": len(legacy_groups),
            "standalone": len(legacy_single),
        }
    )
)
