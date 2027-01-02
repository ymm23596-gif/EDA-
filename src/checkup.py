"""逐案运行本地工具回归。默认不接入工程，也不推送或改写验收记录。"""

import argparse
import json
import os
import shutil
from contextlib import nullcontext
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import controller

ROOT = Path(__file__).resolve().parents[1]


def copy_inputs(root, target):
    """复制案例所需材料。硬件目录重建为空，不复制 Git 配置和本机缓存。"""
    from review_copy import plain

    def copy(path):
        plain(path)
        if path.is_dir():
            for entry in path.iterdir():
                if entry.name != "__pycache__" and entry.suffix != ".pyc":
                    copy(entry)
        elif path.is_file():
            out = target / path.relative_to(root)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, out)
        else:
            raise ValueError("回归输入中有特殊文件")

    for folder in ("src", "modules", "tests"):
        copy(root / folder)
    for folder, names in {
        "": ("AGENTS.md", "GEMINI.md", "CLAUDE.md", "QWEN.md", "README.md", ".gitignore", ".gitattributes"),
        ".eda-master": ("state.json", "handoff.md"),
        "docs": ("变更日志.md", "验收表.md", "视频脚本.md", "模型接入助手.html"),
        "skills": ("eda-master", "pcbagent-integration-hermes", "pcb-skill/current.json", "eda-dc-scenarios", "eda-eco-review"),
    }.items():
        base = root / folder
        if base.is_dir():
            plain(base)
            for name in names:
                if (base / name).exists():
                    plain((base / name).parent)
                    copy(base / name)
    for name in ("projects", "exports", ".local", ".eda-master/local"):
        (target / name).mkdir(parents=True, exist_ok=True)
    # Only the four tracked declaration files, never local design folders.
    for name in ("STM32/parts.json","STM32/C8T6.json","STM32/ZET6.json","ESP32/stock.csv"):
        declaration=root/"projects"/name
        if declaration.is_file():
            plain(declaration.parent)
            copy(declaration)


def run_case(folder, env, timeout, cwd=ROOT):
    try:
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(folder / "run.py")],
            cwd=cwd,
            env=env,
            check=False,
            capture_output=True,
            encoding="utf8",
            errors="strict",
            timeout=timeout,
        )
        if proc.returncode:
            return (
                f"退出码 {proc.returncode} " + (proc.stderr or proc.stdout).strip()[-600:]
            ).strip()
        result = controller.loads(proc.stdout)
        if not isinstance(result, dict) or not result:
            return "需要非空 JSON 对象"
        if any(key in result and result[key] is not True for key in ("ok", "passed", "success")):
            return "案例明确报告失败"
    except subprocess.TimeoutExpired:
        return f"超过 {timeout} 秒"
    except (OSError, ValueError) as exc:
        return str(exc)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--timeout", type=int, default=180, help="每个案例的秒数上限")
    parser.add_argument("--jobs", type=int, default=1, choices=range(1, 9), help="并发进程上限")
    scope=parser.add_mutually_exclusive_group()
    scope.add_argument("--parts",nargs="+",type=str.upper,help="按组成编号运行直接案例与联查案例，例如 M04 S15 G14 T20 MCP")
    parser.add_argument("--plan",action="store_true",help="只列出组成与验证案例，不执行测试。可用 --parts 限定范围")
    scope.add_argument(
        "--modules",
        nargs="+",
        type=str.upper,
        choices=controller.CASES,
        help="定向回归，同时运行公共集成案例",
    )
    parser.add_argument(
        "--report", action="store_true", help="在 .eda-master/local 下记录本轮耗时和结果"
    )
    parser.add_argument("--verify", action="store_true", help="仅核验本地全量回归报告")
    parser.add_argument(
        "--isolated",
        action="store_true",
        help="在临时副本运行，使用空的 projects、exports 和仅本地 Git 协议",
    )
    args = parser.parse_args()
    if args.verify:
        if args.modules or args.parts or args.plan or args.report or args.isolated:
            parser.error("--verify 单独使用")
        status = controller.regression_status(ROOT)
        print(json.dumps(status, ensure_ascii=False))
        raise SystemExit(0 if status["passed"] is True else 1)
    if args.plan and (args.modules or args.isolated or args.report):
        parser.error("--plan 仅可与 --parts 配合")
    if args.timeout < 1:
        parser.error("超时应为正整数")
    cases = sorted(d for d in (ROOT / "tests").glob("case-*") if d.is_dir())
    gaps = controller.coverage(p.name for p in cases if (p / "run.py").is_file())
    if gaps or not controller.master_ok(ROOT):
        raise SystemExit(
            "主控或案例基线不完整，请核对 " + "、".join(gaps or ["AGENTS.md", "GEMINI.md"])
        )
    if args.parts or args.plan:
        import component_index
        try:
            plan = component_index.plan(ROOT,args.parts)
        except (ValueError,OSError) as exc:
            parser.error(str(exc))
        if args.plan:
            print(json.dumps(plan,ensure_ascii=False,indent=2))
            return
        wanted=set(plan["cases"])
        cases=[p for p in cases if p.name in wanted]
    if args.modules:
        prefixes = tuple(f"case-{controller.CASES[k]:02d}-" for k in [*args.modules, "M00"])
        cases = [
            p for p in cases if p.name.startswith(prefixes) or p.name in controller.INTEGRATION
        ]
    local = ROOT / ".eda-master/local"
    local.mkdir(parents=True, exist_ok=True)
    paths = [ROOT / ".local" / name for name in ("m10-deps", "m06-deps")]
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONOPTIMIZE", None)
    start = time.monotonic()
    engine = controller.engine_digest(ROOT)
    generated=controller.generated_digest(ROOT)
    inputs = controller.test_inputs(ROOT)
    materials = controller.audit_digest(ROOT)

    def execute(folder):
        when = time.monotonic()
        with TemporaryDirectory(dir=work / ".eda-master/local") as tmp:
            error = run_case(
                work / "tests" / folder.name,
                dict(env, TEMP=tmp, TMP=tmp, TMPDIR=tmp),
                args.timeout,
                cwd=work,
            )
        print("失败" if error else "通过", folder.name, error or "", flush=True)
        return {
            "case": folder.name,
            "passed": error is None,
            "ms": round((time.monotonic() - when) * 1000),
        }

    if args.isolated:
        from review_copy import workspace

        context = TemporaryDirectory(dir=workspace(ROOT), prefix="check-")
    else:
        context = nullcontext(ROOT)

    with context as directory:
        work = Path(directory)
        if args.isolated:
            copy_inputs(ROOT, work)
            if controller.engine_digest(work) != engine or controller.test_inputs(work) != inputs:
                raise SystemExit("隔离副本的程序或案例与原输入不符")
            for key in list(env):
                if key.startswith(("GIT_", "EDA_")):
                    del env[key]
            env.update(GIT_ALLOW_PROTOCOL="file", GIT_CEILING_DIRECTORIES=str(work.parent))
        paths.insert(0, work / "src")
        env["PYTHONPATH"] = os.pathsep.join(
            [str(p) for p in paths if p.is_dir()]
            + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
        )
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            results = list(pool.map(execute, cases))
        stable = controller.engine_digest(work) == engine and controller.test_inputs(work) == inputs
        stable = stable and controller.generated_digest(work) == generated
    failed = [r["case"] for r in results if not r["passed"]]
    unchanged = (
        stable
        and controller.engine_digest(ROOT) == engine
        and controller.generated_digest(ROOT) == generated
        and controller.audit_digest(ROOT) == materials
        and controller.test_inputs(ROOT) == inputs
    )
    if args.report:
        from tempfile import NamedTemporaryFile

        with NamedTemporaryFile(dir=local, mode="w", encoding="utf8", delete=False) as f:
            json.dump(
                {
                    "schema": "eda-checkup/2",
                    "inputs": inputs,
                    "engine": engine,
                    "materials": materials,
                    "generated": generated,
                    "unchanged": unchanged,
                    "scope": args.modules or args.parts or "full",
                    "jobs": args.jobs,
                    "isolated": args.isolated,
                    "elapsed_ms": round((time.monotonic() - start) * 1000),
                    "passed": unchanged and not failed,
                    "results": results,
                },
                f,
                indent=2,
            )
        Path(f.name).replace(
            local / ("checkup-selected.json" if args.modules or args.parts else "checkup-full.json")
        )
    if not unchanged:
        raise SystemExit("回归期间主控、工具、提交或验收材料发生变化，本轮结果失效")
    print(
        f"工具回归通过 {len(cases) - len(failed)}/{len(cases)}，耗时 {time.monotonic() - start:.1f} 秒。"
    )
    if failed:
        raise SystemExit("失败案例 " + "、".join(failed))


if __name__ == "__main__":
    main()
