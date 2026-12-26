import json
import sys
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

import subprocess
from copy import deepcopy

from bench_compare import index
from bench_report import render
from bench_rows import changes
from controller import read_json
from eda_mcp import call
from workbench import NAMES, request, run

w = run(read_json(CASE.parent / "case-110-century/input.json"))
assert len(index(w)) == 89
same = changes(w, w)
assert same["items"] == [] and same["counts"]["same"] == 222
d = CASE.parent / "case-114-bench-compare"
j, b = read_json(d / "input.json"), read_json(d / "baseline.json")
a, p = request(j, b)
result, _ = request(j, b, "changes")
cmd = [
    sys.executable,
    "-B",
    "-X",
    "utf8",
    str(ROOT / "src/workbench.py"),
    str(d / "input.json"),
    "--changes",
]
assert subprocess.run(cmd, check=False, capture_output=True, timeout=20).returncode == 2
assert (
    json.loads(
        subprocess.check_output(
            cmd + ["--baseline", str(d / "baseline.json")], timeout=20
        )
    )
    == result
    == call("eda_workbench", dict(j, baseline=b, view="changes"))
)
data = result["row_changes"]
assert data["counts"] == {
    "same": 18,
    "changed": 34,
    "added": 27,
    "missing": 18,
    "ambiguous": 0,
    "omitted": 0,
}
assert data["attention"] == {
    "new": 4,
    "persistent": 11,
    "cleared": 2,
    "unmatched_current": 6,
    "unmatched_previous": 6,
}
x = next(
    i
    for i in data["items"]
    if i["action"] == "G19.levels" and i["key"] == {"接收端": "U2"}
)
assert x["cells"]["高裕量V"] == {"before": 0.8, "after": 0.55, "delta": -0.25}
html = render(a, NAMES, p)
assert (
    html.count('class="attention"') == 21
    and html.count('class="rowtag"') == 61
    and "差 -0.25" in html
)
t = deepcopy(a)
rows = t["results"]["G19"]["levels"]["rows"]
rows.reverse()
assert not changes(t, a)["items"]
rows.append(rows[0][:])
assert changes(t, a)["counts"]["ambiguous"] == 3
rows.pop()
rows.pop(0)
assert changes(t, a)["counts"]["missing"] == 1
rows[0][0] = "<script>oops</script>"
assert "&lt;script&gt;oops" in render(a, NAMES, t)
del t["results"]["G19"]
diff = changes(t, a)
assert diff["counts"]["omitted"] == 6 and diff["attention"]["unmatched_previous"] > 0
print(
    json.dumps(
        {
            "passed": True,
            "tables": 89,
            "self_rows": 222,
            "counts": data["counts"],
            "attention": data["attention"],
            "example": x,
        },
        ensure_ascii=False,
        indent=2,
    )
)
