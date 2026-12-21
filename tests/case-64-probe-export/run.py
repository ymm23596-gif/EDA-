import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from copy import deepcopy

import dft
import m08
import m09
import m11


def reject(fn, reason):
    try:
        fn()
    except ValueError as error:
        assert reason in str(error), error
    else:
        raise AssertionError(reason)


base = ROOT / "tests"
u = m11.read_json(base / "case-07-m07-routing/实际输出/结果.json")["fixture"]
p = base / "case-08-m08-finishing"
before = m11.read_json(p / "before.json")
after = m11.read_json(p / "finish.json")
after["probe_datum_ref"] = "合成单板左下原点，X 向右，Y 向上"
for point in after["test_points"]:
    if point.get("type") != "coupler":
        point.update(side="top", access_ref="模拟阻焊开窗复核")
after["review"]["digest"] = m08.fingerprint(u["handoff"]["M08"], after)
finish = m08.assess(u, after, before=before)
assert finish["review_ready"], finish["issues"]
for change in ({"side": "bottom"}, {"access_ref": ""}, {"type": "other"}):
    bad = deepcopy(after)
    bad["test_points"][0].update(change)
    bad["review"]["digest"] = m08.fingerprint(u["handoff"]["M08"], bad)
    assert m08.assess(u, bad, before=before)["issues"][0]["object"] == "DFT"
r = m11.read_json(base / "case-09-m09-drc/review.json")
r["finish_digest"] = finish["finish_digest"]
review = m09.assess(finish, r, m09.Fixture(finish["handoff"]["M09"], r["model"]), [])
assert review["review_ready"], review["issues"]
s = {"finishing": finish, "drc_review": review, "rigor_level": "L2"}
r = m11.read_json(m11.CASE / "request.json")
r.update(selections=["dft"], finish_digest=finish["finish_digest"])
with TemporaryDirectory(dir=m11.CASE) as td:

    def make(req):
        return m11.publish(
            s,
            req,
            Path(td) / "exports",
            "fixture",
            None,
            lambda: None,
            req["fixture_timestamp"],
        )

    assert make(dict(r, selections=[]))["files"] == []
    manifest = make(r)
    folder = ROOT / manifest["folder"]
    m11.verify(folder, manifest, s)
    assert len(manifest["files"]) == 2
    guide = m11.read_json(next(folder.glob("*ProbeGuide.json")))
    assert len(guide["excluded_couplers"]) == 2 and len(guide["points"]) == 2
    from engineering import closeout
    job = m11.read_json(ROOT/"tests/case-70-m24-probe-fit/input.json")
    job["revision"]=manifest["version"]
    fit=job["checks"]["M24"]
    fit.update(guide=guide,pcb_uuid=guide["pcb_uuid"],finish_digest=guide["finish_digest"])
    assert closeout(job,s,manifest)["checks"]==["M24"]
    guide["points"][0]["net"]="OTHER"
    reject(lambda:closeout(job,s,manifest),"M11")
    csv = next(folder.glob("*TestPoints.csv"))
    assert "CLK12M" in csv.read_text("utf-8-sig") and "D_P" not in csv.read_text(
        "utf-8-sig"
    )
    changed = deepcopy(s)
    probes = changed["finishing"]["handoff"]["M11"]["probes"]
    probes["points"][0]["net"] = "+3V3"
    assert b"'+3V3" in dft.files(changed)["TestPoints.csv"]
    reject(lambda: m11.verify(folder, manifest, changed), "设计已变更")
    probes["points"].append(probes["points"][0])
    reject(lambda: dft.files(changed), "重叠")
    reject(lambda: dft.files(dict(s, rigor_level="L1")), "L2/L3")
    reject(lambda: dft.files(m11.fixture()), "缺少")
    csv.write_bytes(csv.read_bytes() + b"x")
    reject(lambda: m11.verify(folder, manifest, s), "长度变化")
print(
    json.dumps(
        {
            "source": "fixture",
            "points": 2,
            "excluded_couplers": 2,
            "files": list(dft.FILES),
            "stale_blocked": True,
            "tamper_blocked": True,
        }
    )
)
