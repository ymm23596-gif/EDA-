"""保留 v0.16 的 79 个入口验证，目录总数按当前版本核对。"""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from bench_report import render
from controller import read_json
from eda_mcp import call, schemas
from workbench import CHILDREN, GROUPS, NAMES, STANDALONE, catalog, input_schema, run

job = read_json(CASE / "input.json")
before = deepcopy(job)
out = run(job)
assert job == before and out == read_json(CASE / "实际输出/结果.json")
assert call("eda_workbench", job) == out
cat = catalog()
ids = [k for codes in cat["parts"].values() for k in codes]
assert len(ids) == len(set(ids)) == cat["total"] == 100
assert len(GROUPS) == 26 and len(STANDALONE) == 14
assert all((ROOT / filename).is_file() for filename in cat["parts"]["共享入口"])
assert all(len(c) == 3 for c in CHILDREN.values())
props = next(
    s["inputSchema"]["properties"] for s in schemas() if s["name"] == "eda_workbench"
)
assert set(props["tools"]["items"]["enum"]) == set(NAMES)
assert props["data"]["properties"] == input_schema()
for src, spec in input_schema().items():
    if "required" in spec and src in job["data"]:
        assert set(spec["required"]) == job["data"][src].keys()
done = set()
for code in NAMES:
    parent = next((k for k, v in CHILDREN.items() if code in v), None)
    base = parent or code
    if base not in out["results"]:
        continue
    src = cat["groups"][base]["source"] if base in GROUPS else code
    result = call(
        "eda_workbench", dict(job, tools=[code], data={src: job["data"][src]})
    )
    expected = out["results"][base]
    if parent:
        if code.startswith("T"):
            expected = expected[code]
        else:
            op = code.split(".")[1]
            expected = {op: expected[op]}
    assert result["results"] == {code: expected}, code
    html = render(result, NAMES)
    assert html.count("<section id=") == 1 and "<table>" in html
    done.add(code)
assert len(done) == 79
for n in [92, 93, 94, 96, 97, 98, 99]:
    folder = next(CASE.parent.glob(f"case-{n}-*"))
    batch = read_json(folder / "input.json")
    assert job["data"].items() >= batch["data"].items()
    snapshot = read_json(folder / "实际输出/结果.json")
    if n <= 94:
        assert snapshot["results"] == out["results"][f"G0{n - 91}"]
    else:
        assert all(out["results"][k] == v for k, v in snapshot.items())
for tools in [["G01", "T01"], ["G04", "G04.best"], ["G06.typo"], ["G27"], ["T21"]]:
    try:
        run(dict(job, tools=tools))
    except ValueError:
        continue
    raise AssertionError(tools)


def cli(*options):
    return subprocess.check_output(
        [sys.executable, "-B", "-X", "utf8", str(ROOT / "src/workbench.py"), *options],
        timeout=30,
    )


assert json.loads(cli("--catalog")) == cat
html = render(out, NAMES)
assert cli(str(CASE / "input.json"), "--html").decode() == html
assert html.count("<table>") == 61
assert (
    json.loads(cli(str(CASE / "input.json"), "--only", "G05.low"))["results"][
        "G05.low"
    ]["low"]
    == out["results"]["G05"]["low"]
)
print(
    json.dumps(
        {"passed": True, "parts": cat["total"], "commands": len(done), "tables": 61}
    )
)
