"""全目录契约、独立入口、兼容性与复核标记。"""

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
from workbench import CHILDREN, GROUPS, NAMES, ORIGINAL, STANDALONE, catalog, run

job = read_json(CASE / "input.json")
original = deepcopy(job)
report = run(job)
r = report["results"]
assert job == original and report == read_json(CASE / "实际输出/结果.json")
assert call("eda_workbench", job) == report
cat = catalog()
ids = [k for section in cat["parts"].values() for k in section]
assert len(ids) == len(set(ids)) == cat["total"] == 100
assert list(GROUPS) == [f"G{i:02}" for i in range(1, 27)]
assert set(STANDALONE) == {f"T{i:02}" for i in (1, 4, 7, *range(10, 21))}
assert all(len(children) == 3 for children in CHILDREN.values())
spec = next(s for s in schemas() if s["name"] == "eda_workbench")["inputSchema"][
    "properties"
]
assert set(spec["tools"]["items"]["enum"]) == set(NAMES)
assert set(spec["data"]["properties"]) == set(job["data"])
for src, fields in spec["data"]["properties"].items():
    payload = job["data"][src]
    assert set(fields.get("required", [])) <= payload.keys()
    for k, sub in fields.get("properties", {}).items():
        nested = sub.get("additionalProperties", {})
        if "required" in nested and k in payload:
            assert all(t.keys() == set(nested["required"]) for t in payload[k].values())
for code in NAMES:
    parent = next((k for k, v in CHILDREN.items() if code in v), None)
    base = parent or code
    src = cat["groups"][base]["source"] if base in GROUPS else base
    sample = dict(job, tools=[code], data={src: job["data"][src]})
    got = call("eda_workbench", sample)
    expected = r[base]
    if parent in ORIGINAL:
        expected = expected[code]
    elif parent:
        op = code.split(".")[1]
        expected = {op: expected[op]}
    assert got["results"] == {code: expected}, code
    page = render(got, NAMES)
    assert page.count("<section id=") == 1
    assert page.count('class="attention"') == attention(got)["count"]
assert len(NAMES) == 115
for n in range(106, 110):
    folder = next(CASE.parent.glob(f"case-{n}-*"))
    sample = read_json(folder / "input.json")
    assert job["data"].items() >= sample["data"].items()
    expected = (
        run(sample)["results"] if n == 106 else read_json(folder / "实际输出/结果.json")
    )
    assert expected == {k: r[k] for k in sample["tools"]}
summary = attention(report)
html = render(report, NAMES)
assert html.count("<table>") == 89 and html.count('data-single="true"') == 14
assert html.count('class="attention"') == summary["count"] == 64
assert {
    "G19.drive",
    "G20.budget",
    "G21.droop",
    "G22.gaps",
    "G23.budget",
    "G24.conflicts",
    "G25.pairs",
    "G26.matrix",
    "T17.match",
    "T18.drift",
    "T20.skew",
} <= {row["source"] for row in summary["items"]}
for sel in [["G23", "G23.frames"], ["G27"], ["T21"], ["G26.idle"]]:
    try:
        run(dict(job, tools=sel))
    except ValueError:
        continue
    raise AssertionError(sel)


def cli(*args):
    return subprocess.check_output(
        [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            str(ROOT / "src/workbench.py"),
            str(CASE / "input.json"),
            *args,
        ],
        timeout=25,
    )


assert json.loads(cli("--attention")) == summary
assert cli("--html").decode() == html
assert json.loads(cli("--catalog")) == cat
print(
    json.dumps(
        {
            "passed": True,
            "parts": len(ids),
            "commands": len(NAMES),
            "tables": 89,
            "marked": summary["count"],
        }
    )
)
