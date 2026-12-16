"""使用虚构器件，验证 S10 审查、同版约束和下游拦截。"""
import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from m02 import read_json
from m09 import project_review, report as drc_report
from m11 import publish
from s10 import assess, attach, guard, report


def run():
    state = read_json(CASE / "upstream.json")
    original = read_json(CASE / "review.json")
    clean = assess(state, original)
    assert clean["ready"], clean["findings"]
    checks = [c["values"] for c in clean["checks"]]
    assert checks[3]["effective_ohm"] == 2350 and 3540 < checks[3]["max_ohm"] < 3541
    assert checks[7]["effective_uf"] == 6 and checks[8]["points"][1]["limit_a"] == 2.4
    assert checks[9]["junction_c"] == 105 and set(clean["feasible_ms"]) == {"on", "off"}

    def change(index, **kwargs):
        record = deepcopy(original)
        record["rows"][index].update(kwargs)
        return assess(state, record)

    def found(result, level, text):
        assert not result["ready"]
        assert any(x["severity"] == level and text in x["symptom"] for x in result["findings"]), result

    bad = deepcopy(original)
    rows = bad["rows"]
    rows.append({**rows[0], "from": "B", "to": "A"})
    rows[2].update(peak_v=5, bias="none")
    rows[3].update(pullups_ohm=[4700], stretch_us=500)
    rows[4]["series_ohm"] = 0
    rows[5]["terminations_ohm"].pop("right")
    rows[6].update(configured="rising", all_open_drain=False)
    rows[7]["nominal_uf"] = 4.7
    rows[8]["points"][1]["id_a"] = 3
    rows[9]["loss_w"] = 1.8
    bad["times_ms"]["off"]["A"] = 4
    failed = assess(state, bad)
    for message in ("死锁", "无联合解", "off B→A", "不兼容", "悬浮", "上拉", "拉伸", "端接",
                    "接收端配置", "推挽", "有效容量", "点 2"):
        found(failed, "缺陷", message)
    found(failed, "风险", "源端")
    found(failed, "风险", "结温")
    for f in failed["findings"]:
        assert "p." in f["evidence"] and f["patch"] and f["location"]
    found(change(3, pullups_ohm=[]), "缺陷", "上拉")
    found(change(3, bus_pf=800), "缺陷", "无解")
    found(change(9, loss_w=2), "缺陷", "结温")
    found(change(9, board_matched=False), "缺失", "热阻")
    found(change(9, theta_ja=float("nan")), "缺失", "数值")
    found(change(7, bias_v=5), "缺失", "曲线点")
    found(change(8, curves=[]), "缺失", "点 2")
    found(change(3, net="OTHER"), "缺失", "网络")
    missing = deepcopy(original)
    missing["rows"][0]["sources"]["U1"]["revision"] = "R0"
    missing["rows"][1]["sources"]["U2"].pop("page")
    missing["rows"].pop(3)
    incomplete = assess(state, missing)
    for msg in ("版本", "page", "未覆盖", "引脚未纳入"):
        found(incomplete, "缺失", msg)
    conflict = deepcopy(original)
    conflict["rows"].append({**conflict["rows"][0], "min_ms": 6, "max_ms": 8})
    found(assess(state, conflict), "缺陷", "无联合解")
    ring = deepcopy(original)
    ring["rows"][0]["min_ms"] = 0
    ring["rows"].append({**ring["rows"][0], "from": "B", "to": "A"})
    ring["times_ms"]["on"]["B"] = 0
    cyclic = assess(state, ring)
    found(cyclic, "缺陷", "死锁")
    assert not any("无联合解" in f["symptom"] for f in cyclic["findings"])

    def reject(fn):
        try:
            fn()
        except ValueError as exc:
            assert "S10" in str(exc), exc
        else:
            raise AssertionError("绕过 S10")

    with TemporaryDirectory(dir=CASE) as tmp:
        folder = Path(tmp)
        review = read_json(next((ROOT/"tests").glob("case-09-*/实际输出/结果.json")))["fixture"]
        state["drc_review"] = review
        simulated = deepcopy(state)
        simulated["manual_review"].update(data_kind="project", proposal_id="P")
        simulated["schematic"].update(data_kind="project", erc={"violations": []})
        simulated["schematic"]["handoff"].update(schematic_uuid="SCH", proposal_id="P")
        simulated["routing"] = dict(review_ready=True, data_kind="project", routing_digest="R", handoff={"M08": {}})
        pre = dict(routing_digest="R", rigor_level="L2", readback_sha256="X", pcb_uuid="PCB")
        request = dict(schematic=dict(uuid="SCH", fingerprint="DEMO-04", pages=[{"uuid":"page"}]),
                       s10=dict(original, data_kind="project"))
        args = SimpleNamespace(client="mock", session="pcb", schematic_session="sch")
        with (patch("m09.ROOT", folder), patch("s1.guard"), patch("m09.gate", return_value=pre),
              patch("m09.native_check", return_value=[]), patch("m09.Native"),
              patch("m09.snapshot", return_value={"sha256":"X","data":{"violations":[]}}),
              patch("m11_source.sources", return_value={"mock": "v1"}),
              patch("m09.assess", return_value=dict(deepcopy(review), data_kind="project"))):
            simulated["drc_review"] = project_review(simulated, {}, request, args)
        assert guard(simulated)["ready"]
        simulated["drc_review"]["handoff"]["M11"]["sources"]["mock"] = "v2"
        reject(lambda: guard(simulated))
        for level in ("L2", "L3"):
            state["rigor_level"] = level
            attach(state, review, None, folder)
            reject(lambda: guard(state))
            assert "安全裕量审查单" in drc_report(review) and "需要画3D外壳吗" not in drc_report(review)
            reject(lambda: publish(state, {"selections": []}, folder, "project", None, None))
            attach(state, review, original, folder)
            receipt = guard(state)
            assert (folder/(receipt["digest"]+".md")).is_file()
            assert "需要画3D外壳吗" in drc_report(review)
            stale = deepcopy(state)
            stale["schematic"]["fingerprint"] = "changed"
            reject(lambda: guard(stale))
            review["finish_digest"] += "x"
            reject(lambda: guard(state))
        review["handoff"].pop("S10")
        state["rigor_level"] = "L1"
        attach(state, review, None, folder)
        assert guard(state) is None
        attach(state, review, bad, folder)
        reject(lambda: guard(state))
    return {"scope": "合成手册和网表", "正常": clean, "越限": failed, "缺资料": incomplete,
            "拦截": ["L2/L3 缺资料", "L1 主动审查未过", "原理图变更", "板版次变更", "空选交付"]}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2, allow_nan=False))
