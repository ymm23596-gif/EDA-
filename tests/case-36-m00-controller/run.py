"""主控、规则、回归目录与输入校验。"""

import sys
import json
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import controller
import m11
import m10


def run():
    info = controller.overview(ROOT)
    assert info["master_ok"] and not info["missing_or_duplicate"], info
    cases = [p.parent.name for p in (ROOT / "tests").glob("case-*/run.py")]
    for key, num in controller.CASES.items():
        name = next(c for c in cases if c.startswith(f"case-{num:02}-"))
        assert key in controller.coverage(set(cases) - {name})
        assert key in controller.coverage([*cases, name + "-copy"])
    with TemporaryDirectory(dir=ROOT / ".eda-master/local") as tmp:
        root = Path(tmp)
        for name in ("AGENTS.md", "GEMINI.md"):
            (root / name).write_bytes((ROOT / name).read_bytes())
        assert controller.master_ok(root)
        hashes = {controller.engine_digest(root)}
        for name in ("AGENTS.md", "GEMINI.md", "modules/S13.md", "skills/pcb-skill/current.json"):
            p = root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("changed", encoding="utf8")
            hashes.add(controller.engine_digest(root))
            assert not controller.master_ok(root)
        assert len(hashes) == 5
        first = controller.audit_digest(root)
        (root / "README.md").write_text("changed", encoding="utf8")
        assert controller.audit_digest(root) != first
        broken = [r'[{"A":1,"\u0041":2}]', "NaN", "Infinity", "-Infinity", "1e999"]
        for text in broken:
            p.write_text(text, encoding="utf-8-sig")
            try:
                m11.read_json(p)
            except ValueError:
                continue
            raise AssertionError(text)
        p.write_text('{"value":0.01}', encoding="utf-8-sig")
        assert m11.read_json(p) == {"value": 0.01}
    review = m11.fixture()["drc_review"]
    assert m10.eligible(review)
    for bad in [False, 0.0, "0", None]:
        assert not m10.eligible(dict(review, drc_count=bad))
    return {
        "主控原文核对": True,
        "主案例覆盖": len(controller.CASES),
        "逐项缺失与重号拦截": 2 * len(controller.CASES),
        "异常输入拦截": len(broken),
        "伪零计数拦截": 4,
        "指纹版本数": len(hashes),
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
