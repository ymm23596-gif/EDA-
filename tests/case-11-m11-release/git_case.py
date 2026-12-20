"""用仓库内的临时裸仓复核双提交、标签落点、远端一致性与重试。"""

import json
import subprocess
from unittest.mock import patch

import m11_git


def check_git(temp):
    remote = temp / "bare"
    repo = temp / "work"
    repo.mkdir()

    def run(*args):
        return (
            subprocess.check_output(["git", *args], cwd=repo, stderr=subprocess.STDOUT)
            .decode()
            .strip()
        )

    run("init", "--bare", "-b", "main", str(remote))
    run("init", "-b", "main")
    run("config", "user.name", "Fixture")
    run("config", "user.email", "fixture@localhost.invalid")
    run("remote", "add", "origin", str(remote))
    run("commit", "--allow-empty", "-m", "fixture")
    run("push", "origin", "main")
    tag = "v1.3-M11"
    folder = "exports/release/demo"
    case = "tests/case.md"
    for name in [
        "README.md",
        "docs/验收表.md",
        "docs/视频脚本.md",
        "docs/变更日志.md",
        case,
        folder + "/Manifest.json",
        ".eda-master/state.json",
    ]:
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(tag + " #嘉立创EDA AI生态热身赛", encoding="utf8")
    state = {
        "repo_url": "https://github.com/fixture/example",
        "release": {},
        "changelog": "docs/变更日志.md",
    }
    manifest = {"tag": tag, "folder": folder, "case_record": case}

    def save(old, new):
        (repo / ".eda-master/state.json").write_text(json.dumps(new), encoding="utf8")

    real = m11_git.git

    def local(*args, **kwargs):
        if args in (("remote", "get-url", "--push", "--all", "origin"),
                    ("remote", "get-url", "--all", "origin")):
            return "git@github.com:fixture/example.git"
        return real(*args, **kwargs)

    with patch.object(m11_git, "ROOT", repo), patch.object(m11_git, "git", local):
        a = m11_git.deliver(state, manifest, save, lambda: None)
        assert a == m11_git.deliver(state, manifest, save, lambda: None)
        assert state["project_baseline_commit"] == run("rev-parse", "--short", tag)
        assert run("rev-parse", tag) == run("rev-parse", "HEAD^")
    return "临时裸仓通过标签、基线登记、远端回读及重复发布"
