"""逐案运行本地工具回归。默认不接入工程，也不推送或改写验收记录。"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def run_case(folder, env, timeout):
    try:
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(folder / "run.py")],
            cwd=ROOT,
            env=env,
            capture_output=True,
            encoding="utf8",
            errors="replace",
            timeout=timeout,
        )
        if proc.returncode:
            return (
                f"退出码 {proc.returncode} " + (proc.stderr or proc.stdout).strip()[-600:]
            ).strip()
        result = json.loads(proc.stdout)
        if not isinstance(result, dict) or not result:
            return "需要非空 JSON 对象"
    except subprocess.TimeoutExpired:
        return f"超过 {timeout} 秒"
    except (OSError, ValueError) as exc:
        return str(exc)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=180, help="每个案例的秒数上限")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("超时应为正整数")
    cases = sorted(d for d in (ROOT / "tests").glob("case-*") if d.is_dir())
    if not cases:
        raise SystemExit("未找到工具案例")
    local = ROOT / ".eda-master/local"
    local.mkdir(parents=True, exist_ok=True)
    paths = [ROOT / ".local" / name for name in ("m10-deps", "m06-deps")]
    paths.append(ROOT / "src")
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONOPTIMIZE", None)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(p) for p in paths if p.is_dir()] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )
    failed = []
    start = time.monotonic()
    for folder in cases:
        with TemporaryDirectory(dir=local) as tmp:
            env.update(TEMP=tmp, TMP=tmp, TMPDIR=tmp)
            error = run_case(folder, env, args.timeout)
        if error is not None:
            failed.append(folder.name)
            print("失败", folder.name, error, flush=True)
        else:
            print("通过", folder.name, flush=True)
    print(
        f"工具回归通过 {len(cases) - len(failed)}/{len(cases)}，耗时 {time.monotonic() - start:.1f} 秒。"
    )
    if failed:
        raise SystemExit("失败案例 " + "、".join(failed))


if __name__ == "__main__":
    main()
