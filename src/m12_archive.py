"""工程内的本机复盘记录与版本化经验。"""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from m01 import knowledge
from m02 import read_json
from m10 import digest
from m11 import jsonfile


def replace_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / "value.json"
        stage.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                         encoding="utf8", newline="\n")
        os.replace(stage, path)


def remember(root, record, result):
    errors = result["evolution"]["issues"]
    notes = list(record.get("remember", []))
    diagnosis = result.get("diagnosis")
    if diagnosis and diagnosis["data_kind"] == "project" and diagnosis["complete"]:
        notes.append(diagnosis["handoff"]["knowledge"])
    dna = []
    if result["review"]:
        dna = [f"{c['location']} · {c['reason']}" for c in record["changes"]]
        for key in ("choice_preference", "layout_preference"):
            if record.get(key):
                dna.append(record[key])
        if record.get("reuse_cost") is True and record.get("cost_attitude"):
            dna.append("跨任务成本偏好 · " + record["cost_attitude"])
    for kind, values in (
        ("blacklist", errors),
        ("dna", dna),
        ("knowledge", notes),
    ):
        known = {row["content"] for row in knowledge(root, "list", kind)}
        for value in values:
            if value.strip() not in known:
                knowledge(root, "add", kind, content=value)
                known.add(value.strip())


def upgrade(root, record, result):
    folder = root / "skills/pcb-skill"
    current = folder / "current.json"
    old = (
        read_json(current)
        if current.exists()
        else {"version": 0, "rules": [], "checks": [], "log": []}
    )
    blacklist = [row["content"] for row in knowledge(root, "list", "blacklist")]
    checks = list(dict.fromkeys(old["checks"] + result["evolution"]["issues"] + blacklist))
    rules = old["rules"].copy()
    if record.get("approve_upgrade") is True:
        for rule in record.get("stable", []):
            if not rule["scope"].strip() or not rule["lesson"].strip():
                raise ValueError("经验须注明适用范围")
            if rule not in rules:
                rules.append(rule)
    if checks == old["checks"] and rules == old["rules"]:
        return old["version"]
    version = old["version"] + 1
    new = {
        "version": version,
        "checks": checks,
        "rules": rules,
        "log": [
            *old["log"],
            {
                "version": version,
                "batch": record["batch"],
                "added_checks": checks[len(old["checks"]) :],
                "added_rules": rules[len(old["rules"]) :],
            },
        ],
    }
    backups = folder / "backups"
    if not (backups / "baseline.json").exists():
        replace_json(backups / "baseline.json", old)
    if (
        not (backups / "latest.json").exists()
        or read_json(backups / "latest.json") != old
    ):
        replace_json(backups / "latest.json", old)
    snapshot = folder / "versions" / f"v{version}.json"
    if snapshot.exists() and read_json(snapshot) != new:
        raise ValueError("已有同号技能版本，保留现场待核对")
    replace_json(snapshot, new)
    entry = folder / "SKILL.md"
    if not entry.exists():
        with entry.open("x", encoding="utf8") as f:
            f.write("""---
name: pcb-skill
description: 在 EDA 智绘大师开工和复盘时核对本工程的已批准经验与历史错误。
---

读取同目录 current.json，播报 version。按每条 rules 的 scope 核对 lesson，逐条检查 checks。
只通过 M12 审核更新。保留 backups 中的基线和上版，按 versions 查看每版的变更记录。
""")
    replace_json(current, new)
    return version


def archive(root, state, record, result, manifest, audit):
    local = root / ".eda-master/local"
    local.mkdir(parents=True, exist_ok=True)
    lock = local / "review.lock"
    with lock.open("x"):
        pass
    try:
        handoff = (root / ".eda-master/handoff.md").read_text(encoding="utf8")
        changes = (root / state["changelog"]).read_text(encoding="utf8")
        payload = {
            "result": result,
            "release": manifest,
            "audit": audit,
            "handoff": handoff,
            "changelog": changes,
        }
        folder = local / "archive" / digest(payload)[:20]
        if not folder.exists():
            folder.parent.mkdir(exist_ok=True)
            with TemporaryDirectory(dir=folder.parent) as work:
                draft = Path(work) / "archive"
                draft.mkdir()
                jsonfile(draft / "Record.json", payload)
                (draft / "Report.md").write_text(result["report"], encoding="utf8")
                jsonfile(draft / "Evaluation.json", result["evolution"])
                draft.rename(folder)
        remember(root, record, result)
        version = upgrade(root, record, result)
        return {
            "archive": folder.relative_to(root).as_posix(),
            "skill_version": version,
            "review": result["review"],
        }
    finally:
        lock.unlink()
