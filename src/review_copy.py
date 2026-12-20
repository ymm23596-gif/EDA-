"""仅在独立工作副本上打开 CLI。源目录不借用作临时空间。"""

from contextlib import contextmanager
from pathlib import Path
import hashlib
import os
import shutil
import stat
import tempfile

from native_checks import require


def plain(path):
    info = path.lstat()
    require(
        not stat.S_ISLNK(info.st_mode)
        and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
        "测试目录不接受链接或重解析点",
    )
    return info


def workspace(root):
    local = root / ".local"
    local.mkdir(exist_ok=True)
    plain(local)
    require(local.resolve(strict=True).parent == root.resolve(strict=True), "本地目录越界")
    return local


def inventory(folder):
    result = {}
    for p in sorted(folder.iterdir()):
        info = plain(p)
        if stat.S_ISDIR(info.st_mode):
            require(p.name not in (".git", ".local", ".eda-master"), "请单独存放一个工程目录")
            result.update(inventory(p))
        else:
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "不支持特殊文件或硬链接")
            with p.open("rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            result[p] = (info.st_size, info.st_mtime_ns, digest)
    return result


@contextmanager
def working_copy(root, source):
    """输入必须是 .local 下专门存放的完整副本。临时目录仅成功退出时删除。"""
    local = workspace(root)
    path = Path(os.path.abspath(source))
    require(
        path.is_relative_to(local)
        and path.parent != local
        and path.suffix.lower() in (".eprj2", ".eprj3"),
        "请将单板测试副本单独放在 .local 子目录内",
    )
    for part in path.relative_to(local).parents:
        plain(local / part)
    plain(path)
    require(
        path.resolve(strict=True).is_relative_to(local.resolve()) and path.is_file(),
        "测试副本路径不合法",
    )
    before = inventory(path.parent)
    require(
        [p for p in before if p.suffix.lower() in (".eprj2", ".eprj3")] == [path],
        "独立测试目录只能有一份工程",
    )
    target = Path(tempfile.mkdtemp(dir=local, prefix="review-"))
    try:
        for src, (size, _, digest) in before.items():
            dst = target / src.relative_to(path.parent)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            with dst.open("rb") as f:
                require(
                    dst.stat().st_size == size
                    and hashlib.file_digest(f, "sha256").hexdigest() == digest,
                    "测试副本校验失败",
                )
        yield target / path.name
    finally:
        require(before == inventory(path.parent), "检查期间输入副本变动，本轮结果无效")
    # 异常、会话归属不明时保留目录，避免删除仍在使用的文件。
    plain(target)
    require(
        target.resolve().parent == local.resolve() and target.name.startswith("review-"),
        "清理目录归属不明",
    )
    shutil.rmtree(target)
