"""检查版本对照在 CLI、模型与离线页的一致性。"""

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
from workbench import NAMES, request, run


def cli(*opts, ok=True):
    p = subprocess.run(
        [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            str(ROOT / "src/workbench.py"),
            str(CASE / "input.json"),
            "--baseline",
            str(CASE / "baseline.json"),
            *opts,
        ],
        check=False,
        capture_output=True,
        timeout=25,
    )
    assert p.returncode == (0 if ok else 2), p.stderr
    return p.stdout.decode()


job = read_json(CASE / "input.json")
base = read_json(CASE / "baseline.json")
frozen = deepcopy((job, base))
expected = read_json(CASE / "实际输出/结果.json")
assert (expected["tables"], expected["rows"], expected["attention"]) == (28, 79, 21)
assert expected["comparison"]["counts"] == {
    "added": 0,
    "changed": 24,
    "same": 4,
    "omitted": 0,
}
for view, opts in (
    ("full", []),
    ("attention", ["--attention"]),
    ("summary", ["--summary"]),
):
    result, prev = request(job, base, view)
    assert (
        result
        == call("eda_workbench", dict(job, view=view, baseline=base))
        == json.loads(cli(*opts))
    )
    assert result["comparison"] == expected["comparison"]
    if view == "summary":
        assert result == expected
    if view == "attention":
        assert result["count"] == expected["attention"]
    if view == "full":
        html = render(result, NAMES, prev)
        assert cli("--html") == html
        assert html.count('data-change="changed"') == html.count("查看上版全部") == 24
        assert html.count('class="attention"') == 21
assert (job, base) == frozen
assert json.loads(cli("--summary", "--only", "G20.budget"))["tables"] == 1
assert not cli("--summary", "--html", ok=False)
spec = next(s for s in schemas() if s["name"] == "eda_workbench")["inputSchema"]
assert set(spec["required"]) == {"revision", "tools", "data"}
assert set(spec["properties"]["baseline"]["properties"]) == set(spec["required"])
for bad in (
    {"baseline": "old.json"},
    {"baseline": None},
    {"baseline": dict(base, view="summary")},
    {"view": "html"},
    {"baseline": {}},
    {"file": "sample"},
):
    try:
        call("eda_workbench", dict(job, **bad))
    except ValueError:
        continue
    raise AssertionError(bad)

# 整组与单项、未执行与零警示分别计数。版本名和指纹独立保存。
a = dict(job, tools=["G19"])
b = dict(job, tools=["G19.levels", "T17"], revision="另一版")
pair, prior = request(b, a)
changes = pair["comparison"]
assert changes["counts"] == {"added": 1, "changed": 0, "same": 1, "omitted": 2}
assert changes["actions"]["G19.drive"]["current_attention"] is None
assert changes["actions"]["T17.match"]["previous_rows"] is None
prior["revision"] = "<script>alert(1)</script>"
pair["revision"] = prior["revision"]
page = render(pair, NAMES, prior)
assert "<script>alert" not in page and page.count("&lt;script&gt;") == 3
assert "本次未运行 G19.drive, G19.fanout" in page
all_tools = read_json(ROOT / "tests/case-110-century/input.json")
assert request(all_tools, all_tools, "summary")[0]["comparison"]["counts"]["same"] == 89
assert run(job) == call("eda_workbench", job)
print(json.dumps({"passed": True, "tables": 28, "changed": 24, "attention": 21}))
