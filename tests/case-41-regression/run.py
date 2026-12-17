import json, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import subprocess

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import controller, checkup


def run():
    local = ROOT / ".eda-master/local"
    local.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=local) as td:
        root = Path(td)

        def put(name, content):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            return path

        names = sorted(path.name for path in (ROOT / "tests").glob("case-*") if path.is_dir())
        for name in names:
            put(f"tests/{name}/run.py", b"pass")
        for name in ("AGENTS.md", "GEMINI.md"):
            put(name, (ROOT / name).read_bytes())
        inputs = [
            put(f"tests/{names[0]}/sample.csv", b"R1"),
            put("src/plugin/index.js", b"1"),
            put("src/requirements-checkup.txt", b"a"),
        ]
        rows = [dict(case=n, passed=True, ms=1) for n in names]
        original = dict(
            schema="eda-checkup/2",
            scope="full",
            engine=controller.engine_digest(root),
            inputs=controller.test_inputs(root),
            passed=True,
            unchanged=True,
            elapsed_ms=100,
            jobs=2,
            results=rows,
        )

        def valid(**kw):
            put(".eda-master/local/checkup-full.json", json.dumps(dict(original, **kw)).encode())
            return controller.regression_status(root)["passed"]

        assert controller.regression_status(root)["passed"] is None
        assert valid()
        put("README.md", b"report")
        assert valid()
        for f in inputs:
            saved = f.read_bytes()
            f.write_bytes(saved + b"2")
            assert valid() is False
            f.write_bytes(saved)
        bad = [
            dict(scope=["M01"]),
            dict(results=rows[:-1]),
            dict(results=rows[:-1] + rows[:1]),
            dict(results=[dict(rows[0], passed=1), *rows[1:]]),
            dict(passed="true"),
            dict(unchanged=False),
            dict(elapsed_ms=True),
            dict(elapsed_ms=0),
            dict(jobs=0),
        ]
        for change in bad:
            assert valid(**change) is False
        cache = controller.audit_digest(root)
        put(".eda-master/local/checkup-full.json", b"{")
        assert controller.audit_digest(root) != cache
        assert controller.regression_status(root)["passed"] is False
        for val in (0, False, "false", None):
            with patch(
                "subprocess.run",
                return_value=subprocess.CompletedProcess([], 0, json.dumps({"ok": val}), ""),
            ):
                assert checkup.run_case(root, {}, 1)
        assert valid()
        return {
            "来源": "临时合成报告",
            "仅改说明后复核": True,
            "材料变更拦截": len(inputs),
            "异常报告拦截": len(bad) + 1,
            "异常成功标记拦截": 4,
        }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
