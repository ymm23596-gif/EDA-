import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import shutil

import prompt_audit
import repo_guard

assert prompt_audit.audit(ROOT)["ok"], prompt_audit.audit(ROOT)
with TemporaryDirectory(dir=ROOT / ".eda-master/local") as td:
    root = Path(td)
    for name in (
        "AGENTS.md",
        "GEMINI.md",
        "QWEN.md",
        "CLAUDE.md",
        ".eda-master/state.json",
        ".eda-master/handoff.md",
    ):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, root / name)
    shutil.copytree(ROOT / "modules", root / "modules")
    assert prompt_audit.audit(root)["ok"]
    for name, extra, keyword in [
        ("modules/M07.md", " K0 S15 M19 红线26", "未定义引用"),
        ("modules/M01.md", "\n　A重复", "八入口"),
        ("modules/M05.md", " 厚径比≥1:8", "旧口径"),
        ("GEMINI.md", " drift", "摘要"),
        (".eda-master/handoff.md", " " + chr(67) + ":/Users/mock", "本机路径"),
        (".eda-master/state.json", "!", "解析失败"),
    ]:
        p = root / name
        data = p.read_bytes()
        p.write_bytes(data + extra.encode())
        assert any(keyword in msg for msg in prompt_audit.audit(root)["issues"])
        p.write_bytes(data)
    secret = "ghp_" + "a" * 32
    (root / "new.txt").write_text("clean", encoding="utf8")
    with patch(
        "repo_guard.subprocess.check_output",
        side_effect=[b"new.txt\0", secret.encode()],
    ) as git:
        result = repo_guard.staged(root)
        assert result == {"new.txt": ["疑似令牌"]} and secret not in str(result)
        assert git.call_args.args[0][-1] == ":new.txt"
    with patch("repo_guard.subprocess.check_output", return_value=b"new.txt\0"):
        try:
            repo_guard.before_commit(root, ["new.txt"])
        except ValueError as e:
            assert "暂存后" in str(e)
        else:
            raise AssertionError("暂存后修改未拦截")
    assert repo_guard.scan(".eda-master/local.json", b"{}")
    assert repo_guard.scan("key.txt", ("-----BEGIN " + "PRIVATE KEY-----").encode())
    assert not repo_guard.scan("docs/README.md", b"https://github.com/owner/repo")
print(
    json.dumps(
        {
            "modules": prompt_audit.audit(ROOT)["modules"],
            "packs": prompt_audit.audit(ROOT)["packs"],
            "negative_cases": 6,
            "staged_secret_blocked": True,
            "unstaged_change_blocked": True,
        }
    )
)
