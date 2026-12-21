"""对 Git 索引中的待提交内容做只读检查。只返回文件名和类别。"""

import argparse
import json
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", required=True, action="store_true")
    parser.parse_args()
    result = staged()
    print(json.dumps({"ok": not result, "findings": result}, ensure_ascii=False))
    raise SystemExit(int(bool(result)))
