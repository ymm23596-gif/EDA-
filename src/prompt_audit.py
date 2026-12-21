"""核对受控提示词、编号、入口和可共享状态。不会重写基线。"""

import json
import re
from pathlib import Path

import controller
from repo_guard import scan

ROOT = Path(__file__).resolve().parents[1]
CHAPTERS = {
    "M04": (1, 3, 4),
    "M05": (5, 6, 16, 17),
    "M06": (7,),
    "M07": (8, 9, 14),
    "M08": (10, 11),
    "M11": (23, 24),
    "M12": (25, 28),
    "S7": (26,),
    "S8": (27,),
    **{f"S{i}": (17 + i,) for i in range(1, 6)},
}
REQUIRED = {
    "schema_version",
    "project_root",
    "repo_url",
    "runtime",
    "task_mode",
    "collaboration_mode",
    "rigor_level",
    "cost_saving_mode",
    "project_baseline_commit",
    "requirements_baseline",
    "pending_risks",
}


def audit(root=ROOT):
    issues = []

    def read(file):
        try:
            return (root / file).read_text("utf-8-sig")
        except (OSError, UnicodeError):
            issues.append(file + " 缺失或非 UTF-8")
            return ""

    if not controller.master_ok(root):
        issues.append("主控全文与受控摘要不一致")
    for entry in ("CLAUDE.md", "QWEN.md"):
        if "[AGENTS.md](AGENTS.md)" not in read(entry):
            issues.append(entry + " 缺少主控入口")
    master = read("AGENTS.md")
    red = next((x for x in master.splitlines() if x.startswith("■全程红线")), "")
    if re.findall(r"[：。](\d+)\.", red) != list(map(str, range(1, 26))):
        issues.append("红线序号缺失或重复")
    ids = set(controller.MODULES) | set(controller.PACKS)
    files = {
        p.stem
        for p in (root / "modules").glob("*.md")
        if re.fullmatch(r"[MS]\d+", p.stem)
    }
    if files != ids:
        issues.append("未登记或缺失的模块 " + ",".join(sorted(files ^ ids)))
    docs = {code: read("modules/" + code + ".md") for code in sorted(ids)}
    valid = ids | {"M00"} | {f"K{i}" for group in CHAPTERS.values() for i in group}
    for code, body in {"M00": master, **docs}.items():
        if code != "M00" and not body.lstrip("# ").startswith("【" + code + " "):
            issues.append(code + " 标题编号不匹配")
        refs = set(re.findall(r"(?<![A-Za-z0-9])[SMK]\d+(?![A-Za-z0-9])", body))
        if refs - valid:
            issues.append(code + " 未定义引用 " + ",".join(sorted(refs - valid)))
        for i in CHAPTERS.get(code, ()):
            if "K" + str(i) not in refs:
                issues.append(f"{code} 缺少 K{i} 归属")
        if any(not 1 <= int(x) <= 25 for x in re.findall(r"红线\s*(\d+)", body)):
            issues.append(code + " 红线越界")
        if re.search(
            r"四段检查清单|九大专项设计流程|六入口|厚径比≥1:8|USB·HDMI 90Ω|0\.3/0\.6mm≈20/10|M01[~～]M(?:1[78]|26)|S1[~～]S(?:1[34]|20)",
            body,
        ):
            issues.append(code + " 残留旧口径")
    if (
        re.findall(r"^　+([A-F]\+?)", docs["M01"], re.MULTILINE)
        != ["A", "A+", "B", "C", "D", "D+", "E", "F"]
        or "八入口" not in docs["M01"]
    ):
        issues.append("M01 八入口不完整")
    if (
        "五组检查清单" not in docs["M09"]
        or "八大专项" not in docs["S6"]
        or re.findall(r"^(\d+)\.", docs["S6"], re.MULTILINE) != list("12345678")
    ):
        issues.append("M09 或 S6 分组不一致")
    for name in ("state.json", "handoff.md"):
        file = ".eda-master/" + name
        text = read(file)
        if name == "state.json":
            try:
                state = controller.loads(text)
                if (
                    not isinstance(state, dict)
                    or REQUIRED - state.keys()
                    or state.get("schema_version") != 1
                    or state.get("project_root") != "."
                ):
                    issues.append("共享状态字段或根路径不匹配")
                text = json.dumps(state, ensure_ascii=False)
            except ValueError:
                issues.append("状态文件解析失败")
        issues.extend(file + " " + issue for issue in scan(file, text.encode()))
    return {
        "ok": not issues,
        "modules": len(controller.MODULES),
        "packs": len(controller.PACKS),
        "issues": issues,
    }


if __name__ == "__main__":
    report = audit()
    print(json.dumps(report, ensure_ascii=False))
    raise SystemExit(int(not report["ok"]))
