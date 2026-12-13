"""按版本发布已验证的工程目录，标签指向产物提交，随后登记该提交的短哈希。"""

import re
import subprocess

from m02 import ROOT


def git(*args, check=True):
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        check=check,
        capture_output=True,
        encoding="utf8",
        errors="replace",
    )
    return result.stdout.strip()


def deliver(state, manifest, save, recheck):
    url = state["repo_url"].removesuffix("/").removesuffix(".git")
    match = re.fullmatch(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", url)
    if not match or git("remote", "get-url", "--push", "origin") not in {
        f"git@github.com:{match[1]}.git",
        f"ssh://git@ssh.github.com:443/{match[1]}.git",
    }:
        raise ValueError("推送地址与工程绑定的 GitHub SSH 仓库不符")
    if git("branch", "--show-current") != "main":
        raise ValueError("请核对当前主分支")

    def commit(title, paths):
        identity = (
            []
            if git("config", "user.email", check=False)
            and git("config", "user.name", check=False)
            else ["-c", "user.name=Codex", "-c", "user.email=codex@localhost.invalid"]
        )
        git(*identity, "commit", "--only", "-m", title, "--", *paths)

    tag = manifest["tag"]
    files = ["README.md", "docs/验收表.md", "docs/视频脚本.md", state["changelog"]]
    for name in files[:2] + [manifest["case_record"]]:
        if tag not in (ROOT / name).read_text(encoding="utf8"):
            raise ValueError(name + " 缺少交付标签 " + tag)
    if "#嘉立创EDA AI生态热身赛" not in (ROOT / files[0]).read_text(encoding="utf8"):
        raise ValueError("README 缺少完整参赛话题")
    git("fetch", "origin", "main")
    git("merge-base", "--is-ancestor", "origin/main", "HEAD")
    recheck()
    folder = manifest["folder"]
    statefile = ".eda-master/state.json"
    tagged = git(
        "rev-parse", "-q", "--verify", "refs/tags/" + tag + "^{commit}", check=False
    )
    if tagged:
        git("merge-base", "--is-ancestor", tagged, "HEAD")
        if git("rev-parse", tagged + ":" + folder + "/Manifest.json") != git(
            "hash-object", "--", folder + "/Manifest.json"
        ):
            raise ValueError("标签已用于其它发布")
        baseline = tagged
    else:
        paths = [folder, statefile, manifest["case_record"], *files]
        recheck()
        git("add", "--", *paths)
        if git("diff", "--cached", "--name-only", "--", *paths):
            commit("M11·交付发布·" + tag, paths)
        else:
            git("cat-file", "-e", "HEAD:" + folder + "/Manifest.json")
        baseline = git("rev-parse", "HEAD")
        git("tag", tag, baseline)
    short = git("rev-parse", "--short", baseline)
    if state.get("project_baseline_commit") != short:
        new = dict(state, project_baseline_commit=short)
        new["release"] = dict(state["release"], baseline_commit=short)
        save(state, new)
        state.update(new)
    git("add", "--", statefile)
    if git("diff", "--cached", "--name-only", "--", statefile):
        commit("M11·发布登记·" + short, [statefile])
    recheck()
    git("push", "--atomic", "origin", "main", "refs/tags/" + tag)
    refs = {
        ref: oid
        for oid, ref in (
            line.split()
            for line in git(
                "ls-remote", "origin", "refs/heads/main", "refs/tags/" + tag
            ).splitlines()
        )
    }
    if (
        refs.get("refs/heads/main") != git("rev-parse", "HEAD")
        or refs.get("refs/tags/" + tag) != baseline
    ):
        raise ValueError("远端版本未核实")
    return {"tag": tag, "baseline": short, "main": refs["refs/heads/main"]}
