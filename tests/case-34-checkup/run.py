"""检查发布条件和回归执行器。未联网，不改变真实仓库。"""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import checkup
import m12


def run():
    local = ROOT / ".eda-master/local"
    local.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=local) as tmp:
        root = Path(tmp)
        for file in ("AGENTS.md", "GEMINI.md", "docs/验收表.md", "docs/视频脚本.md"):
            target = root / file
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("demo", encoding="utf8")
        (root / "README.md").write_text(
            m12.TOPIC
            + "\n## 演示视频\n[仓库](https://example.org)\n## 其他\n[演示视频](https://example.org/v)",
            encoding="utf8",
        )
        (root / "tests/case-01").mkdir(parents=True)
        commits = ["M00", *m12.inventory(root)]
        assert {"M00","M01","M18","M26","M28","S1","S14","S20","S28"} <= set(commits) and len(commits)==len(set(commits))

        def audit(ids):
            history = "\n".join(f"abcd123 2026-12-16 {name}·示例" for name in ids)
            with patch.object(m12, "git", return_value=history):
                return m12.audit(root)

        folder = root / "tests/case-01"
        for name in ("输入说明.md", "预期结果.md", "run.py", "实际输出/结果.json"):
            artifact = folder / name
            artifact.parent.mkdir(parents=True, exist_ok=True)
            artifact.write_text("incomplete", encoding="utf8")
        assert not m12.case_materials(folder)
        artifact.write_text("{}", encoding="utf8")
        assert not m12.case_materials(folder)
        artifact.write_text('{"demo":true}', encoding="utf8")
        assert m12.case_materials(folder)
        artifact.write_text("", encoding="utf8")
        incomplete = audit(commits[:-1])
        assert not incomplete["checks"]["逐模块提交"] and incomplete["incomplete_cases"] == [
            "case-01"
        ]
        assert not incomplete["video"] and not incomplete["competition_ready"]
        assert not incomplete["checks"]["模块正文与程序入口"]
        assert audit(commits)["checks"]["逐模块提交"]
        assert m12.video_links("## 演示视频\n[演示视频](https://example.org/v)") == [
            "https://example.org/v"
        ]
        with (
            patch("subprocess.run", side_effect=subprocess.TimeoutExpired("curl", 1)),
            patch.object(m12, "check_origin"),
            patch.object(m12, "git"),
        ):
            assert m12.public_repo("demo/demo") is None
            assert m12.remote_matches(root, "test") is None
            assert checkup.run_case(root, {}, 1) == "超过 1 秒"
        with patch(
            "subprocess.run",
            return_value=subprocess.CompletedProcess(
                [], 0, '{"private":false,"visibility":"public","full_name":"test/a"}'
            ),
        ):
            assert m12.public_repo("test/a") and not m12.public_repo("test/b")
        for code, out, ok in (
            (0, '{"result":"pass"}', True),
            (0, "{}", False),
            (0, "log", False),
            (1, "{}", False),
        ):
            with patch("subprocess.run", return_value=subprocess.CompletedProcess([], code, out, "")):
                assert (checkup.run_case(root, {}, 1) is None) == ok
    return {
        "来源": "模拟提交记录、网络响应和子进程",
        "检查主控及模块数": len(commits),
        "拦截": [
            "缺专项提交",
            "缺案例资料",
            "普通链接",
            "跨仓库响应",
            "空结果",
            "非 JSON",
            "非零退出",
        ],
        "联网超时": "未验证",
        "单例超时": "失败",
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
