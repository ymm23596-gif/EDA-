"""单机界面管道。渲染子进程不能访问命令行、工程会话或环境凭据。"""

import base64
import json
import os
from pathlib import Path
import re
import subprocess

import controller
from eda_agent import ROOT, CHIPS
from review_copy import plain, workspace

ASSETS = {"board": "pcb", "native": "native", "mcu": "0", "power": "1"}
LIMIT = 4 * 1024 * 1024


def artwork(chip, view, root=ROOT):
    if chip not in CHIPS or view not in ASSETS:
        raise ValueError("仅可预览公开样板")
    folder = root / "projects/STM32"
    plain(folder.parent)
    plain(folder)
    path = folder / f"{chip}-{ASSETS[view]}.png"
    info = plain(path)
    if info.st_nlink != 1 or info.st_size > 4 * 1024 * 1024 or not path.is_file():
        raise ValueError("样板预览文件不可用")
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("无效的预览图")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def pick():
    from tkinter import Tk, filedialog
    from desktop_engine import local_copy

    dialog = Tk()
    dialog.withdraw()
    try:
        dialog.attributes("-topmost", True)
        path = filedialog.askopenfilename(
            parent=dialog,
            initialdir=workspace(ROOT),
            title="在 .local 工程副本目录选择声明",
            filetypes=[("M14", "build-*-authoring.py")],
        )
        return local_copy(path).relative_to(ROOT).as_posix() if path else ""
    finally:
        dialog.destroy()


def envelope(line):
    if len(line) > LIMIT:
        raise ValueError("输入过大")
    value = controller.loads(line)
    if (
        not isinstance(value, dict)
        or set(value) != {"id", "action", "args"}
        or type(value["id"]) is not int
        or not 0 < value["id"] <= 2**53 - 1
        or not isinstance(value["args"], dict)
        or not isinstance(value["action"], str)
        or not re.fullmatch("[a-z_]{1,24}", value["action"])
    ):
        raise ValueError("桌面请求格式不符")
    return value


def handle(actions, raw, send):
    request = envelope(raw)
    name, args, key = request["action"], request["args"], request["id"]

    def progress(text):
        send({"type": "progress", "id": key, "message": str(text)[:520]})

    protected = name in ("board_run", "pipeline", "model_send", "setup")
    if protected:
        send({"type": "busy", "value": True})
    try:
        if name == "artwork" and set(args) == {"chip", "view"}:
            result = artwork(**args)
        elif name == "pick" and not args:
            result = pick()
        else:
            result = actions.call(name, args, progress)
        return {"id": key, "result": result}
    except Exception as e:
        # 不回显含凭据的模型请求、工程序列化数据或子进程命令。
        message = "请检查输入、依赖及文件权限，未获得有效结果。"
        if isinstance(e, ImportError):
            message = "缺少本机依赖，请检查安装指南和 Python 环境。"
        elif isinstance(e, json.JSONDecodeError):
            message = f"JSON 第 {e.lineno} 行、第 {e.colno} 列有误，请检查引号与逗号。"
        elif isinstance(e, (ValueError, RuntimeError)):
            message = str(e)[:400]
        if name == "model_send" and args.get("secret"):
            message = message.replace(str(args["secret"]), "***")
        return {"id": key, "error": message}
    finally:
        if protected:
            send({"type": "busy", "value": False})


def encode(value):
    return (
        json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        + "\n"
    ).encode("utf8")


def serve(proc, actions):
    def send(data):
        proc.stdin.write(encode(data))
        proc.stdin.flush()

    try:
        while True:
            line = proc.stdout.readline(LIMIT + 1)
            if not line:
                break
            if len(line) > LIMIT:
                break
            try:
                answer = handle(actions, line, send)
                send(answer)
            except (ValueError, TypeError, OverflowError, RecursionError):
                send(
                    {"type": "error", "error": "无法处理此消息，请检查内容长度和格式。"}
                )
    except BrokenPipeError:
        pass
    finally:
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
    return proc.wait()


def host_environment():
    # 将应用层 API 密钥留在 Python 父进程。只给窗口提供 Windows 运行所需的环境。
    keys = {
        "SYSTEMDRIVE",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "COMMONPROGRAMFILES",
        "COMMONPROGRAMFILES(X86)",
        "PROCESSOR_ARCHITECTURE",
        "OS",
        "PATH",
        "USERDOMAIN",
        "USERNAME",
        "HOMEDRIVE",
        "HOMEPATH",
    }
    return {key: val for key, val in os.environ.items() if key.upper() in keys}


def launch(incoming=None):
    if os.name != "nt" or os.getenv("EDA_CLASSIC") == "1":
        return False
    from studio_actions import Actions
    from build_studio import ensure

    try:
        binary = ensure(ROOT)
        proc = subprocess.Popen(
            [str(binary)],
            cwd=ROOT,
            env=host_environment(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (
        FileNotFoundError,
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
    ):
        return False
    return serve(proc, Actions(incoming)) != 72
