"""00 主控公共入口。只读取仓库内的规则、输入和回归目录。"""

import hashlib
import json
import math
import re
from collections import Counter
import subprocess

MODULES = {f"M{n:02}": n if n < 18 else 35 for n in range(1, 19)}
PACKS = {f"S{n}": n + 17 for n in range(1, 14)} | {"S14":61}
# 编号与案例的映射同时供主控、模型和回归执行器使用。
EXTENSIONS = {f"M{i}": i + 46 for i in range(19, 27)} | {
    f"S{i}": i + 58 for i in range(15, 21)
} | {"M27":81,"M28":82} | {f"S{i}":i+62 for i in range(21,29)}
MODULES.update({code: n for code, n in EXTENSIONS.items() if code.startswith("M")})
PACKS.update({code: n for code, n in EXTENSIONS.items() if code.startswith("S")})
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
    "case-41-regression",
    "case-42-bom",
    "case-43-release",
    "case-44-native",
    "case-45-client-audit",
    "case-46-print-and-nets",
    "case-47-native-evidence",
    "case-48-batch-guard",
    "case-49-copy-safety",
    "case-50-review-map",
    "case-51-one-choice",
    "case-52-schematic-style",
    "case-53-model-api",
    "case-54-agent-bridge",
    "case-55-model-compare",
    "case-56-model-workbench",
    "case-57-task-mode",
    "case-58-postflight",
    "case-59-eco-review",
    "case-60-review-records",
    "case-62-rule-alignment",
    "case-63-prompt-audit",
    "case-64-probe-export",
    "case-79-engineering",
    "case-80-engineering-diff",
    "case-91-cross-review",
    "case-92-supply",
    "case-93-trace",
    "case-94-lab",
    "case-95-workbench",
    "case-96-signal",
    "case-97-spatial",
    "case-98-factory",
    "case-99-single",
    "case-100-catalog",
    "case-101-bench-core",
    "case-102-signal-plus",
    "case-103-spatial-plus",
    "case-104-factory-plus",
    "case-105-single-plus",
    "case-106-bench-review",
    "case-107-electric",
    "case-108-planning",
    "case-109-quick",
    "case-110-century",
    "case-111-electric-plus",
    "case-112-planning-plus",
    "case-113-quick-plus",
    "case-114-bench-compare",
    "case-115-component-scope",
    "case-116-handoff-evidence",
    "case-117-release-scope",
    "case-118-special-chain",
    "case-119-engineering-limits",
    "case-120-bench-rows",
    "case-121-component-page",
    "case-122-large-board",
    "case-123-preview-recovery",
    "case-124-large-source",
    "case-125-copper-contact",
    "case-126-sheet-move",
    "case-127-pair-screen",
    "case-128-net-utf8",
    "case-129-grid-contact",
    "case-130-assembly-review",
    "case-131-eco-scope",
    "case-132-feedback-review",
    "case-133-rating-review",
    "case-134-series-pair",
    "case-135-plane-projection",
    "case-136-footprint-review",
    "case-137-supply-pins",
    "case-138-schematic-labels",
    "case-139-pin-inventory",
    "case-140-label-clearance",
    "case-141-pin-explorer",
    "case-142-net-case-review",
    "case-143-pour-regression",
    "case-144-pin-readback",
    "case-145-eco-nc-snapshots",
    "case-146-symbol-strokes",
    "case-147-coordinate-review",
    "case-148-sheet-atlas",
    "case-149-symbol-envelope",
    "case-150-reopen-review",
    "case-151-preview-reopen",
    "case-152-annotation-clearance",
    "case-153-atlas-cli",
    "case-154-pad-hole-review",
    "case-155-land-review",
    "case-156-via-stencil",
    "case-157-through-aperture",
    "case-158-route-contact",
    "case-159-trace-review",
    "case-160-reference-paths",
    "case-161-host-agent",
    "case-162-desktop-engine",
    "case-163-studio-workbench",
    "case-164-studio-actions",
    "case-165-studio-window",
    "case-166-file-exchange",
    "case-167-esp32-review",
)
MASTER_SHA256 = "358a106dff0a18293b065dc3c3ba1fedff3db746d933c440c308558e5b10d7ad"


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
    paths = [root / name for name in ("AGENTS.md", "GEMINI.md", "CLAUDE.md", "QWEN.md", "skills/pcb-skill/current.json", "skills/eda-dc-scenarios/SKILL.md", "skills/eda-eco-review/SKILL.md",
        "skills/eda-master/SKILL.md", "skills/pcbagent-integration-hermes/SKILL.md",
        "skills/pcbagent-integration-hermes/agents/openai.yaml")]
    for folder in ("src", "modules"):
        paths.extend(
            p
            for p in (root / folder).rglob("*")
            if "__pycache__" not in p.parts and p.suffix != ".pyc"
        )
    h = hashlib.sha256()
    for file in sorted((p for p in paths if p.is_file()), key=lambda p: p.as_posix()):
        h.update(file.relative_to(root).as_posix().encode() + b"\0")
        h.update(hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).digest())
    return h.hexdigest()


def test_inputs(root):
    """逐案记录整个目录的原始字节，保留二进制与换行差异。"""
    base = root / "tests"
    result = {}
    for folder in sorted(base.glob("case-*")):
        if not folder.is_dir():
            continue
        h = hashlib.sha256()
        for path in sorted(folder.rglob("*")):
            if "__pycache__" in path.parts or path.suffix == ".pyc" or not path.is_file():
                continue
            h.update(path.relative_to(folder).as_posix().encode() + b"\0")
            h.update(hashlib.sha256(path.read_bytes()).digest())
        result[folder.name] = h.hexdigest()
    return result


def generated_digest(root):
    # 接入页嵌入 engine_digest，产物须独立核验，不能回填程序指纹。
    path=root/"docs/模型接入助手.html"
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def regression_status(root):
    """本地证据的完整性和时效检查，不依赖文档提交哈希。"""
    path = root / ".eda-master/local/checkup-full.json"

    def status(ok, reason):
        return {"passed": ok, "reason": reason}

    if not path.is_file():
        return status(None, "缺全量报告，请运行 checkup.py --jobs 4 --report")
    try:
        data = read_json(path)
        if (
            not isinstance(data, dict)
            or data.get("schema") != "eda-checkup/2"
            or data.get("scope") != "full"
        ):
            return status(False, "需要新版全量报告")
        if not master_ok(root) or data.get("engine") != engine_digest(root):
            return status(False, "主控、模块或工具依赖已变更")
        if data.get("generated") != generated_digest(root):
            return status(False, "离线接入页发生变化，请重新验证")
        saved = data.get("inputs")
        if not isinstance(saved, dict):
            return status(False, "缺少案例输入指纹")
        inputs = test_inputs(root)
        changed = sorted(k for k in inputs.keys() | saved.keys() if saved.get(k) != inputs.get(k))
        if changed or inputs != saved:
            return status(False, "案例材料已变更 " + "、".join(changed))
        names = list(inputs)
        if coverage(names) or any(not (root / "tests" / k / "run.py").is_file() for k in names):
            return status(False, "案例入口缺失或重复")
        rows = data.get("results")
        if (
            not isinstance(rows, list)
            or any(not isinstance(r, dict) for r in rows)
            or [r.get("case") for r in rows] != names
        ):
            return status(False, "案例清单缺失、重复或顺序异常")
        times = [data.get("elapsed_ms"), *(r.get("ms") for r in rows)]
        if (
            any(type(t) != int or t < 0 for t in times)
            or max(times) > times[0]
            or type(data.get("jobs")) != int
            or not 1 <= data["jobs"] <= 8
        ):
            return status(False, "耗时或并发记录无效")
        if (
            data.get("unchanged") is not True
            or data.get("passed") is not True
            or any(r.get("passed") is not True for r in rows)
        ):
            return status(False, "回归未全部通过或运行期间材料有变更")
        return {
            "passed": True,
            "reason": "当前工具与案例材料匹配",
            "cases": len(names),
            "elapsed_ms": times[0],
        }
    except (ValueError, OSError, RecursionError):
        return status(False, "报告或材料无法读取")


def audit_digest(root):
    """M12 的只读缓存还依赖提交、参赛文档与本地回归证据。"""
    paths = [
        root / name
        for name in (
            "README.md",
            "docs/验收表.md",
            "docs/视频脚本.md",
            ".eda-master/local/checkup-full.json",
        )
    ]
    head = b""
    if (root / ".git").exists():
        head = subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"], cwd=root, timeout=10)
    h = hashlib.sha256(head)
    h.update(json.dumps(test_inputs(root), sort_keys=True).encode())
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
    numbers = []
    for name in names:
        found = re.fullmatch(r"case-([0-9]{2,6})-.+", name)
        if not found:
            missing.append(name)
        else:
            numbers.append(int(found[1]))
    missing.extend(f"案例重号 {n:02}" for n,total in Counter(numbers).items() if total>1)
    return missing


def overview(root):
    names = [p.parent.name for p in (root / "tests").glob("case-*/run.py")]
    return {
        "master_ok": master_ok(root),
        "modules": len(MODULES),
        "packs": len(PACKS),
        "missing_or_duplicate": coverage(names),
        "engine": engine_digest(root),
        "regression": regression_status(root),
    }
