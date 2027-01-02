"""在本仓库内组装 Windows 本机运行时和启动器，不下载安装包，不复制用户配置。"""

import os
import sys
import shutil
import subprocess
import tempfile
from pathlib import Path

from review_copy import workspace, plain

ROOT = Path(__file__).resolve().parents[1]


def build():
    if sys.platform != "win32" or sys.version_info < (3, 11):
        raise SystemExit("本机打包需要 Windows 与安装了 Tcl/Tk 的 CPython 3.11+")
    folder = workspace(ROOT) / "desktop"
    folder.mkdir(exist_ok=True)
    plain(folder)
    tmp = folder / "tmp"
    tmp.mkdir(exist_ok=True)
    plain(tmp)
    target = folder / "runtime"
    dest = ROOT / "EDA-Studio.exe"
    base = Path(sys.base_prefix)
    compiler = (
        Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    )
    if (
        not compiler.is_file()
        or not (base / "tcl").is_dir()
        or not (base / "LICENSE.txt").is_file()
    ):
        raise SystemExit(
            "缺少本机 .NET Framework 编译器或完整 CPython，可直接运行 Start-EDA.cmd"
        )
    if dest.exists() or target.exists():
        raise SystemExit("已存在运行时或启动器，未覆盖。源码更新后直接重新打开即可。")
    os.environ["TMP"] = os.environ["TEMP"] = str(tmp)
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        stage = Path(staging)
        out = stage / "runtime"
        out.mkdir()
        for name in (
            "python.exe",
            "pythonw.exe",
            "LICENSE.txt",
            "python*.dll",
            "vcruntime*.dll",
        ):
            for f in base.glob(name):
                shutil.copyfile(f, out / f.name)
        for name in ("Lib", "DLLs", "tcl"):
            shutil.copytree(
                base / name,
                out / name,
                ignore=shutil.ignore_patterns(
                    "site-packages",
                    "__pycache__",
                    "*.pyc",
                    "test",
                    "tests",
                    "idlelib",
                    "*.pdb",
                    "ensurepip",
                ),
            )
        packages = out / "Lib/site-packages"
        packages.mkdir()
        for dep in ("numpy", "shapely", "PIL"):
            for directory in [
                Path(sys.prefix) / "Lib/site-packages",
                ROOT / ".local/m06-deps",
            ]:
                if not (directory / dep).is_dir():
                    continue
                for part in [
                    directory / dep,
                    directory / (dep + ".libs"),
                    *directory.glob(("pillow" if dep=="PIL" else dep) + "-*.dist-info"),
                ]:
                    if part.is_dir():
                        shutil.copytree(
                            part,
                            packages / part.name,
                            ignore=shutil.ignore_patterns(
                                "__pycache__", "*.pyc", "tests"
                            ),
                        )
                break
        subprocess.run(
            [
                out / "python.exe",
                "-I",
                "-B",
                "-X",
                "utf8",
                "-c",
                "import sys,tkinter;sys.path.insert(0,'src');import eda_desktop,client_audit,m14;assert len(eda_desktop.agent.catalog())==100",
            ],
            check=True,
            cwd=ROOT,
        )
        subprocess.run(
            [
                compiler,
                "/nologo",
                "/codepage:65001",
                "/target:winexe",
                "/r:System.Windows.Forms.dll",
                "/out:" + str(stage / dest.name),
                str(ROOT / "src/desktop_launcher.cs"),
            ],
            check=True,
        )
        out.rename(target)
        (stage / dest.name).rename(dest)
    print("已生成 EDA-Studio.exe。须与仓库及 .local/desktop/runtime 一起使用。")


if __name__ == "__main__":
    build()
