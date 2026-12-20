"""在临时根目录模拟工程交接，不写当前工程或个人库。"""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
import m02
import m03
import m04
import m14
import s7
import s10
import workflow
from m02 import read_json


def run():
    blocked = []

    def reject(label, call):
        try:
            call()
        except (OSError, ValueError):
            blocked.append(label)
        else:
            raise AssertionError(label)

    c = next(CASE.parent.glob("case-04-*"))
    plan, ev, drawing = [
        dict(read_json(c / f), data_kind="project")
        for f in ("plan.json", "evidence.json", "drawing.json")
    ]
    state = plan["example_context"]
    now = m02.timestamp(plan["example_time"])
    assert m02.review(state,plan,now)["card"]["assembly"]["question"]
    for part in plan["parts"]:
        part["mount"]="贴片"
    plan["mounting"]="贴片"
    plan["confirmed_id"]=ev["proposal_id"]=drawing["proposal_id"]=m02.proposal_id(state,plan)
    with (
        TemporaryDirectory(dir=CASE) as td,
        patch.dict(os.environ, {"EDA_SHARED_LOCK": "", "EDA_M13_OWNER": ""}),
    ):
        root = Path(td)
        d = root / ".eda-master"
        d.mkdir()
        path = d / "state.json"
        path.write_text(json.dumps(state), encoding="utf8")
        hand = d / "handoff.md"
        hand.write_text("历史交接\n", encoding="utf8")

        def save(n, r):
            prior = read_json(path)
            workflow.record(root, prior, n, r)
            saved = read_json(path)
            assert saved["workflow"]["module"] == f"M{n:02}" and "历史交接" in hand.read_text("utf8")
            return saved

        x = dict(m02.review(state, plan, now), data_kind="project")
        reject("样例写入", lambda: save(2, dict(x, data_kind="fixture")))
        reject("无基线", lambda: workflow.advance({}, 2, x))
        reject("选型未决", lambda: save(2, dict(x, questions=["pending"])))
        two = save(2, x)
        assert two["selection"]["confirmed_id"] == plan["confirmed_id"]
        reject("状态过期", lambda: workflow.record(root, state, 2, x))
        y = m03.assess(two, plan, ev, now)
        reject("方案变化", lambda: save(3, dict(y, proposal_id="other")))
        three = save(3, y)
        assert three["library_checks"] and three["datasheets_read"]
        assert y["drawing_question"] == m04.schematic_style.question()
        with patch("m04.native_check", return_value=[]) as check:
            pending = m04.evaluate(three, plan, ev, drawing, now, "mock")
            assert not pending["review_ready"] and pending["options"] == y["drawing_question"]["options"]
            check.assert_not_called()
            for page in drawing["pages"]:
                for item in page["components"]:
                    item["parameter_visible"] = True
                for marker in page["labels"]:
                    marker["kind"] = {"VOUT": "port", "GND": "Ground", "VIN": "label"}[marker["net"]]
            drawing["wiring"] = m04.schematic_style.plan(
                drawing, "其它", {"description": "电源输入实接，输出跨页用端口，地用符号",
                                "base": "传统画法", "nets": {"VIN": "实线", "VOUT": "实线"}})
            z = m04.evaluate(three, plan, ev, drawing, now, "mock")
            check.assert_called_once()
            assert z["review_ready"] and z["handoff"]["wiring"] == drawing["wiring"], z["issues"]
        reject("原生 ERC 非零", lambda: save(4, dict(z, erc=dict(z["erc"], errors=1))))
        try:
            save(4, dict(z, handoff=dict(z["handoff"], wiring=None)))
        except ValueError as exc:
            assert "画法" in str(exc)
        else:
            raise AssertionError("缺少画法的结果不能进入 M05")
        four = save(4, z)
        assert four["workflow"]["next"] == "M05"
        # 以下仅测试阶段间传递与指纹拒绝。各模块案例的板卡彼此独立。
        prior = four
        for n in range(5, 10):
            r = read_json(next(CASE.parent.glob(f"case-{n:02}-*/实际输出/结果.json")))["fixture"]
            r["data_kind"] = "project"
            key = {
                5: "fingerprint",
                6: "fingerprint",
                7: "layout_digest",
                8: "routing_digest",
                9: "finish_digest",
            }[n]
            upstream = prior[workflow.STAGES[n - 1]][key]
            reject(f"M{n:02} 旧指纹", lambda n=n, r=r, key=key: save(n, dict(r, **{key: "old"})))
            r[key] = upstream
            # 用同一个虚拟板号串联独立样例，回归跨阶段身份检查。
            if n in (5, 6):
                r["handoff"][f"M{n+1:02}"]["pcb_uuid"] = "MOCK-PCB-07"
            if n == 9:

                def check_margin(handoff):
                    result = workflow.advance(prior, 9, dict(r, handoff=handoff))
                    assert result["drc_review"]["review_ready"] is True
                    assert result["workflow"]["ready"] is False
                    assert result["workflow"]["next"] == "S10"
                    assert "未放行" in result["stage"]

                check_margin(r["handoff"])
                check_margin(dict(r["handoff"], next=["S10"], S10={"ready": False}))
                margin = dict(
                    ready=True,
                    data_kind="project",
                    checks=["模拟审查"],
                    findings=[],
                    binding=s10.binding(prior, r),
                )
                check_margin(dict(r["handoff"], S10=dict(margin, digest="stale")))
                r["handoff"]["S10"] = dict(margin, digest=s10.digest(margin))
            prior = save(n, r)
        assert prior["workflow"]["ready"] and prior["workflow"]["next"] == "M10 或 M11"
        assert prior["drc_review"]["review_ready"]
        stale = dict(prior, workflow={"ready": False, "next": "S10"})
        assert workflow.advance(stale, 9, r)["workflow"]["ready"]
        assert workflow.describe({}, "M15", {}, False, "M05")["workflow"]["next"] == "M15"
        original = path.read_bytes(), hand.read_bytes()
        workflow.record(root, prior, 3, y)
        assert read_json(path) == prior
        assert (path.read_bytes(), hand.read_bytes()) == original
        invalid = dict(y, review_ready=False, issues=["模拟缺资料"], handoff=None)
        real = os.replace

        def fail(src, dest):
            if dest == path:
                raise OSError("模拟写失败")
            real(src, dest)

        with patch("workflow.os.replace", fail):
            reject("保存失败回滚", lambda: save(3, invalid))
        assert (path.read_bytes(), hand.read_bytes()) == original
        with workflow.write_session(d / "local/m13"):
            reject("写会话互斥", lambda: save(3, invalid))
        after = save(3, invalid)
        assert not after["workflow"]["ready"] and after["workflow"]["next"] == "M03"
        assert all(not after[workflow.STAGES[n]]["review_ready"] for n in range(3, 10))
        assert not after["release"]["files"] and not after["pipeline"]["complete"]
        assert len(list((d / "local/checkpoints").glob("*.json"))) == 9
        reject("越过未通过的审查", lambda: save(4, z))
        assert hand.read_text("utf8").count("<!-- workflow -->") == 2
        (root / "src").mkdir()
        (root / "modules").mkdir()
        hashes = [m14.engine_digest(root)]
        for file in ("src/s13.py", "modules/S13.md", "src/workflow.py"):
            (root / file).write_text("revision", encoding="utf8")
            hashes.append(m14.engine_digest(root))
        assert len(set(hashes)) == 4
    assert not s7.triggers(
        {"schematic": {"handoff": {"part_codes": {"R1": "XYZ"}, "programmable": False}}}
    )
    assert s7.triggers({"schematic": {"handoff": {"programmable": True}}}) == ["programmable"]
    for n in range(2, 9):
        res = subprocess.run(
            [
                sys.executable,
                "-B",
                str(ROOT / f"src/m{n:02}.py"),
                "--example",
                "test.json",
                "--record",
            ]
            if n >= 5
            else [sys.executable, "-B", str(ROOT / f"src/m{n:02}.py"), "--example", "--record"],
            capture_output=True,
            encoding="utf8",
            timeout=15,
        )
        assert res.returncode == 2 and "--record 只能" in res.stderr, res.stderr
    return {
        "scope": "隔离状态机，M02～M04 合成输入与模拟 ERC，M05～M09 只测交接",
        "stages": 8,
        "S10": "缺失、待审、摘要失效均暂停，同版模拟审查通过后继续",
        "backups": 9,
        "blocked": blocked,
        "example_blocks": 7,
        "cache_keys": len(set(hashes)),
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
