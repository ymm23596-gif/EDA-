"""对 Git 索引中的待提交内容做只读检查。只返回文件名和类别。"""

import argparse
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = re.compile(
    r"(?:^|/)(?:\.env(?:\..*)?|id_(?:rsa|ed25519|ecdsa)(?:\.pub)?|"
    r"\.eda-master/local(?:\.json|/.*)|\.ssh/.*|[^/]+\.(?:key|pem|p12|pfx))$",
    re.IGNORECASE,
)
CHECKS = {
    "本机路径": re.compile(
        r"(?<![\w])(?:[a-z]:[\\/]+[^\\/\s]|/(?:home|users)/[^/\s]+/)", re.IGNORECASE
    ),
    "私钥": re.compile(r"-----BEGIN (?:[\w ]+ )?PRIVATE KEY-----"),
    "疑似令牌": re.compile(
        r"\b(?:gh[pousr]_[\w]{25,}|github_pat_[\w]{30,}|sk-[\w-]{24,}|AKIA[A-Z0-9]{16})"
    ),
    "疑似明文凭据": re.compile(
        r"""(?i)(?:https?://[^/\s:@]+:[^/\s@]+@|(?:api[_-]?key|secret|password|access[_-]?token)["']?\s*[:=]\s*["']?[a-z0-9_+/.=-]{12,})"""
    ),
}


def scan(name, data):
    if PRIVATE.search(name):
        return ["本地配置或密钥文件"]
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    elif b"\0" in data:
        return []  # 二进制文件仅查文件名，不声称已检查压缩包和图片内容
    else:
        text = data.decode("utf-8-sig", errors="replace")
    return [key for key, pattern in CHECKS.items() if pattern.search(text)]


def staged(root=ROOT, paths=()):
    def git(*args):
        return subprocess.check_output(["git", "--literal-pathspecs", *args], cwd=root)

    if paths and git("diff", "--name-only", "-z", "--", *paths):
        raise ValueError("发布文件在暂存后发生变化，请重新核对")
    raw = git(
        "diff",
        "--cached",
        "--no-renames",
        "--name-only",
        "--diff-filter=ACMT",
        "-z",
        "--",
        *paths,
    )
    failures = {}
    for item in raw.split(b"\0"):
        if item:
            name = item.decode("utf8")
            issues = scan(name, git("cat-file", "blob", ":" + name))
            if issues:
                failures[name] = issues
    return failures


def before_commit(root, paths):
    failures = staged(root, paths)
    if failures:
        raise ValueError("提交前检查未通过 " + json.dumps(failures, ensure_ascii=False))


def remote():
    """只读核验 SSH 目标和主分支，不修改 known_hosts 或尝试写入。"""
    import controller
    from m11_git import check_origin

    state = controller.loads((ROOT / ".eda-master/state.json").read_text("utf-8-sig"))
    url = check_origin(state["repo_url"])
    response = subprocess.run(
        ["git", "ls-remote", "--exit-code", url, "refs/heads/main"],
        cwd=ROOT,
        timeout=25,
        capture_output=True,
        check=True,
        env={
            **os.environ,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o UpdateHostKeys=no",
        },
    )
    head = response.stdout.split()
    if (
        len(head) != 2
        or head[1] != b"refs/heads/main"
        or not re.fullmatch(rb"[a-f0-9]{40,64}", head[0])
    ):
        raise ValueError("远端应答不符")
    return head[0].decode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--staged", action="store_true")
    action.add_argument("--remote", action="store_true")
    if parser.parse_args().remote:
        try:
            head = remote()
        except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
            raise SystemExit(
                "远端只读核验未通过，请检查仓库绑定、SSH 授权、主机记录、网络与 main 是否已创建。"
            ) from None
        print(json.dumps({"ssh_read": True, "main": head, "push_verified": False}))
        raise SystemExit(0)
    result = staged()
    print(json.dumps({"ok": not result, "findings": result}, ensure_ascii=False))
    raise SystemExit(int(bool(result)))
