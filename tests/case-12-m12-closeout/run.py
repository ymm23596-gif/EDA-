"""合成复盘，个人条目与经验库仅写入用例的临时目录。"""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from m01 import knowledge, status
from m11 import fixture, lineage, read_json
from m12 import archive, inventory, released, report
from m12_review import QUESTION, TEMPLATES


def run():
    state = fixture()
    record = read_json(CASE / "request.json")
    m = released(state, True)
    result = report(state, record, m)
    assert len(m["files"]) == 3
    assert result["compatibility"] and result["changes"]

    def check(level="L2", **kwargs):
        return report(dict(state, rigor_level=level), dict(record, **kwargs), m)

    assert check(choice=None) == {"question": QUESTION}
    assert not check(choice="B")["review"] and "question" in check(choice="C")
    assert not check("L1", choice=None)["templates"] and check("L1")["review"]
    assert check("L3", choice=None)["review"]
    assert len(check(templates=list(TEMPLATES))["templates"]) == 10
    metrics = result["evolution"]["evaluation"]["model"]
    assert metrics["failure_rate"] == 0.05 and metrics["compliance"] == 0.9
    rejected = []

    def reject(name, fn):
        try:
            fn()
        except ValueError:
            rejected.append(name)
        else:
            raise AssertionError(name)

    reject("L3 跳过复盘", lambda: check("L3", choice="B"))
    reject("遗漏 M09 风险", lambda: check(risks=[]))
    reject("遗漏技能", lambda: check(matrix={}))
    reject("计数错误", lambda: check(metrics=dict(record["metrics"], failures=25)))
    reject(
        "M16 未完成",
        lambda: check(triggered=["M16"], matrix={"M16": record["matrix"]["S10"]}),
    )
    for change in [
        {"source": "仿真"},
        {"source": "解析估算"},
        {"source": "推算", "scope": "认证"},
        {"status": "已投产"},
        {"risk": "未知"},
    ]:
        claims = [dict(record["claims"][0], **change)]
        reject(str(change), lambda edited=claims: check(claims=edited))
    empty = dict(
        state,
        release={
            "status": "未选任何产物",
            "files": [],
            "design_digest": lineage(state),
        },
    )
    assert not released(empty, False)["files"]
    reject(
        "空选后改版", lambda: released(dict(empty, layout={"revision": "old"}), False)
    )
    reject(
        "发布后改版", lambda: released(dict(state, layout={"revision": "old"}), True)
    )
    entries=inventory(ROOT)
    assert set(entries)=={p.stem for p in (ROOT/"modules").glob("*.md") if p.stem[1:].isdigit()}
    assert "S14" in entries and all(value.startswith("已有入口") for value in entries.values())
    with TemporaryDirectory(dir=CASE) as temp:
        root = Path(temp)
        for name in (
            ".eda-master/state.json",
            ".eda-master/handoff.md",
            "AGENTS.md",
            "docs/变更日志.md",
        ):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes((ROOT / name).read_bytes())
        project = read_json(root / ".eda-master/state.json")

        def save(r):
            return archive(root, project, r, report(state, r, m), m, {})

        first = save(record)
        assert save(record) == first and first["skill_version"] == 1
        assert not status(root)["pcb_skill"]["rules"]
        assert not any(
            "成本" in row["content"] for row in knowledge(root, "list", "dna")
        )
        approved = dict(record, approve_upgrade=True, reuse_cost=True)
        assert save(approved)["skill_version"] == 2
        assert save(approved)["skill_version"] == 2
        assert len(knowledge(root, "list", "knowledge")) == 1
        assert len(knowledge(root, "list", "dna")) == 4
        assert "丝印压焊盘" in status(root)["preflight"]
        assert status(root)["pcb_skill"]["rules"] == record["stable"]
        backup = root / "skills/pcb-skill/backups"
        assert read_json(backup / "baseline.json")["version"] == 0
        assert read_json(backup / "latest.json")["version"] == 1
        assert len(list(backup.iterdir())) == 2
        assert (root / first["archive"] / "Report.md").read_text(
            encoding="utf8"
        ) == result["report"]
    return {
        "data_kind": "fixture",
        "分级": "L1/L2/L3 通过",
        "拒绝": rejected,
        "自检模块数": len(inventory(ROOT)),
        "可选模板": len(TEMPLATES),
        "升级": "0 → 1 → 2，重试无重复，保留基线与最近版本",
        "评测": result["evolution"],
        "个人数据": "仅临时库",
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
