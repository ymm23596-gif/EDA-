"""M13 无桌面运行入口。每个工程仅由一个受托执行器写入。"""

import argparse
import controller
import json
import os
import platform
import subprocess
import sys
import time

from m01 import ROOT, probe, query
from m02 import read_json
from m10 import digest
from m11 import STATE, save_state
from m13_runtime import (
    LOCAL,
    SERVICES,
    binding,
    capture,
    command,
    plan,
    stage_context,
    store,
    writer,
)


def config():
    return {
        "token": os.environ["OPENCLAW_GATEWAY_TOKEN"],
        "sender": os.environ["EDA_SENDER"],
        "account": os.environ["EDA_ACCOUNT"],
    }


def notify(text):
    settings = config()
    subprocess.run(
        [
            "openclaw",
            "message",
            "send",
            "--channel",
            "openclaw-weixin",
            "--account",
            settings["account"],
            "--target",
            settings["sender"],
            "--message",
            text,
        ],
        check=True,
        timeout=35,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def doctor():
    status = probe("lceda-pro")
    if not status["connected"] or not status["version_match"]:
        raise ValueError("EDA 桥接断开或版本不匹配")
    status["capabilities"] = {}
    for cls, method in (
        ("PCB_Drc", "check"),
        ("SCH_Drc", "check"),
        ("PCB_ManufactureData", "getGerberFile"),
    ):
        doc = query(
            "lceda-pro", "doc", "api", "--class-name", cls, "--method-name", method
        )
        if not doc.get("returns"):
            raise ValueError("CLI 方法须人工核实")
        status["capabilities"][cls + "." + method] = True
    return status


def execute(root, stamp, progress):
    local = root / ".eda-master/local/m13"
    with writer(local) as owner:
        if stamp != binding(root):
            raise ValueError("已确认计划发生变化")
        stages = plan(root)
        for stage in stages:
            module = stage["module"]
            context = stage_context(root, module)
            key = digest([stage["phase"], context])
            if stage["cache"]:
                from m12 import audit

                key = digest([key, audit(root)])
            with store(local) as data:
                if data.get("paused"):
                    return "已暂停"
                cached = stage["cache"] and data["cache"].get(module) == key
                data["status"] = module + (" 已复用只读检查" if cached else " 开始执行")
                message = data["status"]
            progress(message)
            if stages != plan(root):
                raise ValueError("输入或模块版本改变，需重新确认")
            if cached:
                continue
            with store(local) as data:
                if data.get("paused"):
                    return "已暂停"
            if "s9_ticket" in stage:
                from s9 import run_locked
                task = run_locked(root, stage["s9_ticket"], stage["phase"], progress, "clawbot")
                if not task["result"]["verified"]:
                    return "S9 暂停，详见工程内任务报告。" + " / ".join(task["result"]["options"])
                with store(local) as data:
                    data["status"] = module + " 已回读"
                continue
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-X",
                    "utf8",
                    "src/" + module.lower() + ".py",
                    *stage["args"],
                ],
                cwd=root,
                env={
                    **{
                        key: value
                        for key, value in os.environ.items()
                        if key
                        not in {"OPENCLAW_GATEWAY_TOKEN", "EDA_ACCOUNT", "EDA_SENDER"}
                    },
                    "EDA_M13_OWNER": owner,
                },
                check=True,
                timeout=1800,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            with store(local) as data:
                if stage["cache"]:
                    data["cache"][module] = key
                data["status"] = module + " 已执行"
            progress(module + " 已执行")
    return "计划已执行"


def service():
    doctor()
    with store(LOCAL) as data:
        if data.pop("running", False):
            data.update(status="任务曾中断，请人工复核后重新确认", paused=True)
            data.pop("job", None)
    deadline = time.monotonic() + 60
    while True:
        if time.monotonic() >= deadline:
            doctor()
            deadline = time.monotonic() + 60
        with store(LOCAL) as data:
            shot = data.pop("capture", False)
            stamp = None if shot else data.pop("job", None)
            if stamp:
                data["running"] = True
        if shot:
            try:
                info = capture(LOCAL, "用户指令")
                message = info["timestamp"] + " 截图已留在工程本地，" + info["purpose"]
            except (OSError, ValueError, subprocess.SubprocessError):
                message = "截图不可用，无法观察虚拟显示内容。请查人工接力单"
            notify(message)
        if stamp:
            message = "执行异常中断"
            try:
                doctor()
                message = execute(ROOT, stamp, notify)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                message = "执行停止，请核对输入、工程锁、CLI 及人工接力单"
            finally:
                with store(LOCAL) as data:
                    data["running"] = False
                    data["status"] = "已暂停" if data.get("paused") else message
            notify(message)
        time.sleep(1)


def health():
    if platform.system() != "Linux":
        raise ValueError("当前为本机环境，服务器验收待执行")
    distro = platform.freedesktop_os_release()
    if distro["ID"] != "ubuntu" or tuple(map(int, distro["VERSION_ID"].split("."))) < (
        22,
        4,
    ):
        raise ValueError("需要 Ubuntu Server 22.04 或更新版本")
    settings = config()
    details = doctor()
    services = {
        unit: all(
            subprocess.run(
                ["systemctl", cmd, "--quiet", unit + ".service"], check=False
            ).returncode
            == 0
            for cmd in ("is-active", "is-enabled")
        )
        for unit in SERVICES
    }
    with store(LOCAL) as data:
        channel = 0 <= time.time() - data.get("verified_at", 0) <= 600 and data.get(
            "channel"
        ) == digest([settings["account"], settings["sender"], settings["token"]])
    shots = sorted((LOCAL / "screens").glob("*/Manifest.json"))
    image = False
    if shots:
        from m10 import file_digest

        image = 0 <= time.time() - shots[-1].stat().st_mtime <= 600 and read_json(
            shots[-1]
        )["sha256"] == file_digest(shots[-1].parent / "Screen.png")
    phases = [stage["phase"] for stage in plan(ROOT)]
    return {
        "platform": "linux",
        "mode": "server",
        "remote_channel": channel,
        "services": services,
        "screenshot": image,
        "doctor": details,
        "cache_baseline": phases,
        "ready": all(services.values()) and channel and image and bool(phases),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "action",
        choices=[
            "client",
            "bridge",
            "channel",
            "capture",
            "verify",
            "local",
            "failure",
        ],
    )
    parser.add_argument("--window", default="root")
    parser.add_argument("--crop")
    parser.add_argument("--reason", choices=["用户指令", "质量门禁"])
    parser.add_argument("--unit", choices=SERVICES)
    args = parser.parse_args()
    LOCAL.mkdir(parents=True, exist_ok=True)
    if args.action == "client":
        subprocess.run(
            ["lceda-pro", "open"], check=True, timeout=90, stdout=subprocess.DEVNULL
        )
        while True:
            doctor()
            time.sleep(30)
    elif args.action == "bridge":
        service()
    elif args.action == "channel":
        print(command(controller.loads(sys.stdin.read()), config()))
    elif args.action == "capture":
        print(
            json.dumps(
                capture(LOCAL, args.reason, args.window, args.crop), ensure_ascii=False
            )
        )
    elif args.action == "verify":
        with writer(LOCAL):
            runtime = health()
            print(json.dumps(runtime, ensure_ascii=False))
            if not runtime["ready"]:
                return 2
            state = read_json(STATE)
            save_state(state, dict(state, runtime=runtime, server_deployment=runtime))
    elif args.action == "local":
        print(execute(ROOT, binding(ROOT), print))
    elif args.action == "failure":
        if not args.unit:
            parser.error("缺少失败服务名")
        (LOCAL / (args.unit + ".failed")).write_text(
            "服务停止，请核查 journalctl 和人工接力单", encoding="utf8"
        )
        notify(args.unit + " 已停止，需本机检查")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        print(
            "M13 操作未完成，详见 docs/报告/M13-人工接力操作单.md。错误类型 "
            + type(exc).__name__,
            file=sys.stderr,
        )
        sys.exit(1)
