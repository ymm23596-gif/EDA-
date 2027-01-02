"""单机界面管道。渲染子进程不能访问命令行、工程会话或环境凭据。"""

import base64
import json
import os
import re
import subprocess
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile

import controller
from eda_agent import ROOT, CHIPS
from review_copy import plain, workspace

ASSETS = {"board": "pcb", "native": "native", "mcu": "0", "power": "1"}
ESP_ART = {"board":"PCB", "mcu":"MCU-GPIO", "power":"POWER-CONTROL"}
LIMIT = 4 * 1024 * 1024


def artwork(chip, view, root=ROOT):
    if chip == "ESP32" and view in ESP_ART:
        family, image = "ESP32", ESP_ART[view]
    elif chip in CHIPS and view in ASSETS:
        family, image = "STM32", f"{chip}-{ASSETS[view]}"
    else:
        raise ValueError("仅可预览公开样板")
    folder = root / "projects" / family
    plain(folder.parent)
    plain(folder)
    path = folder / f"{image}.png"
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


def appearance(settings=None, root=ROOT):
    """仅记住外观的两个开关，拒绝路径、自由文本和其它字段。"""
    default = {"light": False, "collapsed": False}
    if settings is not None and (
        settings.keys() != default.keys()
        or any(type(v) is not bool for v in settings.values())
    ):
        raise ValueError("无效外观设置")
    try:
        directory = workspace(root) / "desktop"
        directory.mkdir(exist_ok=True)
        plain(directory)
        path = directory / "appearance.json"
        if path.exists():
            info = plain(path)
            if info.st_nlink != 1 or info.st_size > 128:
                raise ValueError("外观设置文件无效")
        if settings is None:
            value = json.loads(path.read_bytes())
            if (
                isinstance(value, dict)
                and value.keys() == default.keys()
                and all(type(v) is bool for v in value.values())
            ):
                return value
            return default
        with NamedTemporaryFile(dir=directory, delete=False) as f:
            f.write(encode(settings))
        os.replace(f.name, path)
        return settings
    except (OSError, ValueError):
        if settings is None:
            return default
        raise


def with_tables(result):
    """与已有 HTML 报告复用列定义，限制窗口首屏数据，原始结果保留全部行。"""
    from bench_report import tables

    proposal = result.get("proposal", result)
    if proposal.get("tool") != "workbench":
        return result
    display = []
    remaining = 500
    for code, group in proposal["local_result"].get("results", {}).items():
        for key, title, columns, rows in tables(code, group):
            rows = list(rows)
            display.append(
                dict(
                    code=code,
                    key=key,
                    title=title,
                    columns=columns.split(),
                    rows=rows[:remaining],
                    total=len(rows),
                )
            )
            remaining -= min(remaining, len(rows))
    return dict(result, display_tables=display)


def exchange(name, args):
    """文件协作只允许本机创建、列举和回读。回复内容不得作为新操作分发。"""
    import file_exchange as fx

    if name == "exchange_list" and not args:
        return fx.list_tasks()
    if not all(isinstance(v, str) for v in args.values()):
        raise ValueError("文件任务参数需为文本")
    if name == "exchange_create" and set(args) == {"module", "task"}:
        return fx.create(args["module"], args["task"])
    if name == "exchange_load" and set(args) == {"id"}:
        result = fx.load(args["id"])
        if result.get("review") is not None:
            result["review"] = with_tables(result["review"])
        return result
    raise ValueError("文件任务参数无效")


def handle(actions, raw, send):
    request = envelope(raw)
    name, args, key = request["action"], request["args"], request["id"]

    def progress(text):
        send({"type": "progress", "id": key, "message": str(text)[:520]})

    if name=="design_run":
        def capture(path):
            if path.name in ("sch1.png","sch2.png","pcb.png") and path.stat().st_size<2000000:
                send({"type":"design_image","id":key,"label":path.name,
                      "png":base64.b64encode(path.read_bytes()).decode("ascii")})
        progress.capture=capture

    protected = name in ("board_run", "pipeline", "model_send", "setup", "exchange_create","design_run","design_undo")
    if protected:
        send({"type": "busy", "value": True})
    try:
        if name == "artwork" and set(args) == {"chip", "view"}:
            result = artwork(**args)
        elif name == "pick" and not args:
            result = pick()
        elif name == "appearance":
            result = appearance(args)
        elif name in ("exchange_list", "exchange_load", "exchange_create"):
            result = exchange(name, args)
        else:
            result = actions.call(name, args, progress)
        if name in ("init", "appearance"):
            settings = appearance() if name == "init" else result
            send({"type": "chrome", "light": settings["light"]})
            if name == "init":
                result["appearance"] = settings
        if name in ("review", "model_send"):
            result = with_tables(result)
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
        if not all(
            (ROOT / "src/studio" / f).is_file()
            for f in ("index.html", "board.js", "studio.js", "studio.css")
        ):
            return False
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
        BadZipFile,
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
    ):
        return False
    return serve(proc, Actions(incoming)) == 0
