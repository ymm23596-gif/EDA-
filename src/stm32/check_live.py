"""从 Git 提取独立的已提交参考板，在本次隐藏会话检查 ERC、DRC 和物理数据。"""

import argparse
import io
import json
from pathlib import Path, PurePosixPath
import stat
import sys
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from audit import inspect
from design import ROOT
import client_audit as ca
from review_copy import workspace, working_copy
from review_html import payload, prepare, save


def archive(chip, target):
    if chip not in ("C8T6", "ZET6"):
        raise ValueError("未知的参考板")
    title = "STM32F103" + chip
    base = PurePosixPath("projects", title, title)
    commit = (
        subprocess.check_output(["git", "rev-parse", "--verify", "HEAD"], cwd=ROOT, timeout=10)
        .decode("ascii")
        .strip()
    )
    data = subprocess.check_output(
        ["git", "archive", "--format=zip", commit, "--", str(base)], cwd=ROOT, timeout=60
    )
    with ZipFile(io.BytesIO(data)) as files:
        for entry in files.infolist():
            if entry.is_dir():
                continue
            name = PurePosixPath(entry.filename)
            if (
                ".." in name.parts
                or "\\" in entry.filename
                or ":" in entry.filename
                or stat.S_ISLNK(entry.external_attr >> 16)
                or not name.is_relative_to(base)
            ):
                raise ValueError("Git 快照含不支持的路径")
            out = target.joinpath(*name.relative_to(base).parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open("xb") as f:
                f.write(files.read(entry))
    return target / (title + ".eprj3"), commit


def check(chip, report=None):
    bridge = ca.m01.probe(ca.CLIENT)
    if not bridge["ready"] or bridge["result_channel"] is not True:
        raise ValueError("请先确认客户端桥接已就绪")
    ca.signatures()
    out = prepare(ROOT, report) if report else None
    with ca.write_session(), TemporaryDirectory(dir=workspace(ROOT)) as tmp:
        source, commit = archive(chip, Path(tmp))
        print(f"正在检查 {source.stem} 的 Git 副本 {commit[:8]}", file=sys.stderr, flush=True)
        with working_copy(ROOT, source) as private, ca.isolated(private) as key:
            summary, board = ca.collect(
                key, reference=lambda raw: inspect(chip, raw, finished=True)
            )
    summary.update(commit=commit, bridge=bridge["bridge_version"], session_closed=True)
    if out:
        save(out, 1, payload(source.stem, summary, board))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chip", choices=["C8T6", "ZET6"])
    parser.add_argument("--report", type=Path, help="保存到 .local 直属新目录")
    args = parser.parse_args()
    result = check(args.chip, args.report)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["clear"] else 2)
