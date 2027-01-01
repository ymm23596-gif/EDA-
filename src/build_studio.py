"""在本地编译 64 位 Windows 工作台。仅显式 --download 允许下载固定版本 SDK。"""

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from review_copy import plain, workspace

ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.0.2903.40"
SDK_URL = (
    "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/"
    f"{VERSION}/microsoft.web.webview2.{VERSION}.nupkg"
)
SDK_SHA256 = "ef128016dd1e51c59178c827ed5b8aa3322c57afa8675d930f8109505542ad74"
CONTENTS = (
    "lib/net462/Microsoft.Web.WebView2.Core.dll",
    "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
    "runtimes/win-x64/native/WebView2Loader.dll",
    "LICENSE.txt",
    "NOTICE.txt",
)
APP = "StudioHost.exe"


def directory(folder):
    folder.mkdir(exist_ok=True)
    plain(folder)
    if not folder.is_dir():
        raise ValueError("本机工作台目录无效")
    return folder


def digest(path):
    if plain(path).st_nlink != 1 or not path.is_file():
        raise ValueError("工作台文件须为独立的普通文件")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked(path):
    if digest(path) != SDK_SHA256:
        raise ValueError("WebView2 SDK 校验失败，请先检查本机 sdk.zip")


def local_sdk(root):
    if sys.platform != "win32":
        raise OSError("新版桌面需要 Windows 64 位系统")
    return directory(directory(workspace(root) / "desktop") / "webview")


def _run(args, cwd):
    env = dict(os.environ, TMP=str(cwd), TEMP=str(cwd), TMPDIR=str(cwd))
    subprocess.run(
        args,
        cwd=cwd,
        env=env,
        timeout=130,
        check=True,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def download(root):
    sdk = local_sdk(root)
    dest = sdk / "sdk.zip"
    if dest.exists():
        checked(dest)
        return
    with TemporaryDirectory(dir=sdk) as name:
        work = Path(name)
        archive = work / dest.name
        _run(
            [
                Path(os.environ["WINDIR"]) / "System32/curl.exe",
                "--disable",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "--location",
                "--max-redirs",
                "5",
                "--max-time",
                "120",
                "--fail",
                "--silent",
                "--show-error",
                "--output",
                archive,
                SDK_URL,
            ],
            work,
        )
        checked(archive)
        archive.rename(dest)


def ensure(root=ROOT):
    """只使用工作区内已验证的 SDK。普通启动不联网，也不运行安装程序。"""
    root = Path(root).resolve()
    sdk = local_sdk(root)
    archive = sdk / "sdk.zip"
    if not archive.is_file():
        raise FileNotFoundError(
            "请先使用 python src/build_studio.py --download 准备桌面组件"
        )
    checked(archive)
    source = root / "src/studio_host.cs"
    output = directory(sdk / "bin")
    app = output / APP
    stamp = output / "build.sha256"
    tag = SDK_SHA256 + ":" + digest(source) + ":" + digest(Path(__file__).resolve())
    with ZipFile(archive) as z:
        required = {Path(entry).name: z.read(entry) for entry in CONTENTS}
    if app.exists() and stamp.exists():
        plain(stamp)
        if stamp.read_text("ascii") == tag + ":" + digest(app) and all(
            (output / k).exists()
            and digest(output / k) == hashlib.sha256(v).hexdigest()
            for k, v in required.items()
        ):
            return app
    compiler = (
        Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    )
    if not compiler.is_file():
        raise FileNotFoundError("本机未安装 .NET Framework 64 位 C# 编译器")
    with TemporaryDirectory(dir=sdk) as name:
        work = Path(name)
        for k, v in required.items():
            (work / k).write_bytes(v)
        _run(
            [
                compiler,
                "/nologo",
                "/codepage:65001",
                "/optimize+",
                "/target:winexe",
                "/platform:x64",
                "/r:System.Windows.Forms.dll",
                "/r:System.Drawing.dll",
                "/r:System.Web.Extensions.dll",
                "/r:Microsoft.Web.WebView2.Core.dll",
                "/r:Microsoft.Web.WebView2.WinForms.dll",
                "/out:" + APP,
                source,
            ],
            work,
        )
        (work / stamp.name).write_text(tag + ":" + digest(work / APP), "ascii")
        for name in (*required, APP, stamp.name):
            path = output / name
            if path.exists() and digest(path) == digest(work / name):
                continue
            (work / name).replace(path)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--download", action="store_true", help="仅在缺少 SDK 时从微软 NuGet 下载"
    )
    args = parser.parse_args()
    try:
        if args.download:
            download(ROOT)
        print(ensure(ROOT).relative_to(ROOT))
    except subprocess.CalledProcessError as error:
        print(
            (error.stdout or error.stderr or b"").decode("utf8", "replace")[:1500],
            file=sys.stderr,
        )
        sys.exit("桌面组件准备失败，请检查网络、依赖与编译器")
    except (ValueError, OSError, BadZipFile, subprocess.SubprocessError) as error:
        sys.exit(str(error))
