"""主控、流程、专项与独立工具互不占号，核对 JSON、HTML 和模型调用。"""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from bench_report import render
from controller import MODULES, PACKS, read_json
from eda_mcp import call, schemas
from workbench import LEGACY, LEGACY_NAMES, NAMES, run

assert len(MODULES) == len(PACKS) == 28 and len(LEGACY) == 3 and len(LEGACY_NAMES) == 9
assert len({"M00", *MODULES, *PACKS, *LEGACY_NAMES}) == 66
job = read_json(CASE / "input.json")
original = deepcopy(job)
doc = run(job)
assert original == job and doc == read_json(CASE / "实际输出/结果.json")
assert doc == call("eda_workbench", job)
schema = next(e for e in schemas() if e["name"] == "eda_workbench")
assert schema["inputSchema"]["properties"]["tools"]["items"]["enum"] == list(NAMES)
assert schema["annotations"]["readOnlyHint"]
html = render(doc, NAMES)
assert html.count("<section id=") == 9 and "default-src 'none'" in html
for code in LEGACY_NAMES:
    single = dict(job, tools=[code])
    one = call("eda_workbench", single)
    assert one["results"] == {code: doc["results"][code]}
    assert render(one, NAMES).count("<section id=") == 1
for n in (92, 93, 94):
    other = next(CASE.parent.glob(f"case-{n}-*"))
    sample = read_json(other / "input.json")
    assert sample["data"].items() <= job["data"].items()
    assert read_json(other / "实际输出/结果.json")["results"] == {
        c: doc["results"][c] for c in sample["tools"]
    }
for wrong in (["M00"], ["T01", "T01"], [], ["S1"], ["T21"]):
    try:
        call("eda_workbench", dict(job, tools=wrong))
    except ValueError:
        continue
    raise AssertionError("不允许的编号")
probe = deepcopy(job)
probe["revision"] = "<i>{{links}}</i>"
probe["data"]["trace"]["pins"]["U1.1"] = "<script>alert(1)</script>"
probe["data"]["trace"]["pins"]["J1.1"] = probe["data"]["trace"]["pins"]["U1.1"]
page = render(run(probe), NAMES)
assert (
    "<script>alert" not in page
    and "&lt;i&gt;{{links}}&lt;/i&gt;" in page
    and "&lt;script&gt;" in page
)


def cli(*opts, body=None):
    return subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(ROOT / "src/workbench.py"), *opts],
        input=body or json.dumps(job).encode(),
        check=False,
        capture_output=True,
        timeout=15,
    )


assert json.loads(cli().stdout) == doc
assert cli("--html").stdout.decode() == html
assert list(json.loads(cli("--only", "T04").stdout)["results"]) == ["T04"]
assert cli(body=b'{"revision":"a","revision":"b"}').returncode == 2
assert cli(body=b"x" * 1048577).returncode == 2
print(json.dumps({"passed": True, "tools": len(LEGACY_NAMES), "total": 66, "offline": True}))
