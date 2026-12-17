"""00 主控公共入口。只读取仓库内的规则、输入和回归目录。"""

import hashlib
import json
import math
import subprocess

MODULES = {f"M{n:02}": n if n < 18 else 35 for n in range(1, 19)}
PACKS = {f"S{n}": n + 17 for n in range(1, 14)}
CASES = {**MODULES, **PACKS, "M00": 36}
INTEGRATION = (
    "case-31-eda-doctor",
    "case-32-workflow",
    "case-33-cli-source",
    "case-34-checkup",
    "case-37-release-manual",
    "case-38-state-guard",
    "case-39-catalog",
    "case-40-assembly",
)
MASTER_SHA256 = "328afc8125c546b7fec61ad4d5c937609247223769130c9d029ac0afa4b32d8f"


def _unique(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError(f"重复的字段或引脚号：{key}")
        obj[key] = value
    return obj


def _finite(number):
    value = float(number)
    if not math.isfinite(value):
        raise ValueError("禁止非有限数值或浮点溢出")
    return value


def loads(data):
    return json.loads(data, object_pairs_hook=_unique, parse_constant=_finite, parse_float=_finite)


def read_json(path):
    try:
        return loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise ValueError(f"{path.name} 输入无效，{exc}") from exc


def master_ok(root):
    for name in ("AGENTS.md", "GEMINI.md"):
        file = root / name
        if (
            not file.is_file()
            or hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != MASTER_SHA256
        ):
            return False
    return True


def engine_digest(root):
    """跨系统统一换行，新增、改名、删除任一依赖均改变指纹。"""
    paths = [root / name for name in ("AGENTS.md", "GEMINI.md", "skills/pcb-skill/current.json")]
    paths.extend((root / "src").glob("*.py"))
    paths.extend((root / "modules").glob("*.md"))
    h = hashlib.sha256()
    for file in sorted((p for p in paths if p.is_file()), key=lambda p: p.as_posix()):
        h.update(file.relative_to(root).as_posix().encode() + b"\0")
        h.update(hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).digest())
    return h.hexdigest()


def audit_digest(root):
    """M12 还依赖检出提交、参赛文档与逐案例材料。"""
    paths = [root / name for name in ("README.md", "docs/验收表.md", "docs/视频脚本.md")]
    for case in sorted((root / "tests").glob("case-*")):
        if case.is_dir():
            paths.extend(
                case / f for f in ("输入说明.md", "预期结果.md", "run.py", "实际输出/结果.json")
            )
    head = b""
    if (root / ".git").exists():
        head = subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"], cwd=root, timeout=10)
    h = hashlib.sha256(head)
    for path in paths:
        h.update(path.relative_to(root).as_posix().encode() + b"\0")
        h.update(hashlib.sha256(path.read_bytes()).digest() if path.is_file() else b"-")
    return h.hexdigest()


def coverage(names):
    """按编号和入口双向核对。空目录和同号冒名案例均不能补足缺口。"""
    names = list(names)
    missing = []
    for module, number in CASES.items():
        prefix = f"case-{number:02}-"
        matching = [name for name in names if name.startswith(prefix)]
        if len(matching) != 1 or not matching[0].startswith(prefix + module.lower() + "-"):
            missing.append(module)
    missing.extend(case for case in INTEGRATION if case not in names)
    return missing


def overview(root):
    names = [p.parent.name for p in (root / "tests").glob("case-*/run.py")]
    return {
        "master_ok": master_ok(root),
        "modules": len(MODULES),
        "packs": len(PACKS),
        "missing_or_duplicate": coverage(names),
        "engine": engine_digest(root),
    }
