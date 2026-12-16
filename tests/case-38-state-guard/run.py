"""跨板与跨模块写回回归。"""

import json
import sys
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import m11
import workflow
import s9
from m12_archive import replace_json


def run(root):
    rejected = []

    def reject(name, action):
        try:
            action()
        except (ValueError, OSError):
            rejected.append(name)
        else:
            raise AssertionError(name)

    source = dict(pcb_uuid="A", rigor_level="L2")
    upstream = dict(
        review_ready=True, data_kind="project", fingerprint="same", handoff={"M06": source}
    )
    old = dict(
        pcb_preflight=upstream,
        requirements_baseline=["DEMO"],
        rigor_level="L2",
        release_selection={"selections": ["bom"]},
        closeout={"old": True},
        final_commit_ref="old",
        project_baseline_commit="old",
    )

    def result(**change):
        return dict(upstream, handoff={"M07": dict(source, **change)})

    reject("跨板", lambda: workflow.advance(old, 6, result(pcb_uuid="B")))
    reject("降级", lambda: workflow.advance(old, 6, result(rigor_level="L1")))
    clean = workflow.advance(old, 6, result())
    stale = {"release_selection", "closeout", "final_commit_ref", "project_baseline_commit"}
    assert not stale.intersection(clean)
    prev = {"requirements_baseline": ["DEMO"], "rigor_level": "L2"}
    summary = {"complete": True, "drc": 0, "next": "M11"}
    after = workflow.describe(dict(prev, pipeline=summary), "M14", summary, True, "M11")
    before = "用户交接\n"
    notes = workflow.render_handoff(before, after["workflow"])
    s9.check_transition(prev, after, before, notes, "M14")
    reject("交接夹带", lambda: s9.check_transition(prev, after, before, notes + "内容", "M14"))
    reject(
        "基线漂移",
        lambda: s9.check_transition(
            prev, dict(after, requirements_baseline=[]), before, notes, "M14"
        ),
    )
    reject("只读委托写入", lambda: s9.check_transition(prev, after, before, notes, "M05"))
    folder = root / ".eda-master"
    folder.mkdir()
    path = folder / "state.json"
    hand = folder / "handoff.md"
    hand.write_text(before, encoding="utf8")
    replace_json(path, dict(old, flag=False))
    original = path.read_bytes(), hand.read_bytes()
    reject("布尔与数值混用", lambda: workflow.persist(root, dict(old, flag=0), clean))
    reject("非有限值", lambda: replace_json(path, {"x": float("nan")}))
    prior = m11.read_json(path)
    reject("过期交接", lambda: workflow.persist(root, prior, clean, handoff=("old", "changed")))
    real = os.replace

    def crash(src, dst):
        if dst == path:
            raise OSError("模拟写入中断")
        real(src, dst)

    with patch("workflow.os.replace", crash):
        reject("S9 写回中断", lambda: workflow.persist(root, prior, clean, handoff=(before, notes)))
    assert original == (path.read_bytes(), hand.read_bytes())
    with patch.object(m11, "ROOT", root), patch.object(m11, "STATE", path):
        m11.save_state(prior, dict(prior, release={"status": "未选任何产物", "files": []}))
    assert not (stale - {"release_selection"}).intersection(m11.read_json(path))
    assert hand.read_bytes() == original[1]
    (checkpoint,) = (folder / "local/checkpoints").glob("*.json")
    assert m11.read_json(checkpoint) == {"state": prior, "handoff": before}
    return {
        "来源": "隔离目录与模拟交接",
        "拦截": rejected,
        "允许本次 M14 交接": True,
        "中断恢复原文": True,
        "备份回读": True,
        "发布变动清理旧归档": True,
    }


if __name__ == "__main__":
    with TemporaryDirectory(dir=Path(__file__).parent) as tmp:
        print(json.dumps(run(Path(tmp)), ensure_ascii=False, indent=2))
