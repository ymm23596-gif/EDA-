"""按版本发布已验证的工程目录，标签指向产物提交，随后登记该提交的短哈希。"""

import re
import subprocess

from m02 import ROOT
from repo_guard import before_commit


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


def check_origin(url):
    """Git 允许多个推送地址，读取全部有效地址后再决定是否发出文件。"""
    repo = url.removesuffix("/").removesuffix(".git")
    match = re.fullmatch(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", repo)
    if not match:
        raise ValueError("绑定仓库格式不符")
    name = match[1]
    allowed = {f"git@github.com:{name}.git", f"ssh://git@ssh.github.com:443/{name}.git"}
    push = git("remote", "get-url", "--push", "--all", "origin").splitlines()
    fetch = git("remote", "get-url", "--all", "origin").splitlines()
    if (len(push) != 1 or push[0] not in allowed or len(fetch) != 1
            or fetch[0] not in allowed | {repo, repo + ".git"}):
        raise ValueError("须绑定唯一的 GitHub SSH 推送地址，拉取与推送仓库须一致")
    return push[0]


def deliver(state, manifest, save, recheck):
    check_origin(state["repo_url"])
    if git("branch", "--show-current") != "main":
        raise ValueError("请核对当前主分支")

    def commit(title, paths):
        identity = (
            []
            if git("config", "user.email", check=False)
            and git("config", "user.name", check=False)
            else ["-c", "user.name=Codex", "-c", "user.email=codex@localhost.invalid"]
        )
        before_commit(ROOT, paths)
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
    if state.get("project_baseline_commit") != short or state["release"].get("baseline_commit") != short:
        new = dict(state, project_baseline_commit=short)
        new["release"] = dict(state["release"], baseline_commit=short)
        save(state, new)
        state.update(new)
    git("add", "--", statefile)
    if git("diff", "--cached", "--name-only", "--", statefile):
        commit("M11·发布登记·" + short, [statefile])
    recheck()
    check_origin(state["repo_url"])
    git("push", "--atomic", "origin", "main", "refs/tags/" + tag)
    check_origin(state["repo_url"])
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
