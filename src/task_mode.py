"""本地单任务委托。任务结束或切换工程后恢复逐题确认。"""

import argparse
import hashlib
import json
import re
import sys
import uuid
from pathlib import Path

import controller

ROOT = Path(__file__).resolve().parents[1]
DANGER = (
    "全自动模式会持续到本次任务结束。AI 可能误判需求、选错封装或误改设计，导致成品不理想、返工或打样损失。"
    "随时说「退出全自动模式」恢复逐题确认。质量检查、原工程保护、未授权导出和外发限制仍生效。"
)
ON = ("全自动模式", "开启全自动模式")
OFF = ("退出全自动模式", "关闭全自动模式", "结束全自动模式", "停止全自动模式")


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf8",
        )
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def anchor(root):
    path = root / ".eda-master/state.json"
    state = controller.read_json(path) if path.exists() else {}
    identity = [
        state.get("project_name"),
        state.get("task_id") or state.get("requirements_baseline"),
    ]
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def status(root=None):
    root = root or ROOT
    path = root / ".eda-master/local/task-mode.json"
    off = {"automatic": False, "task": None}
    if not path.is_file():
        return off
    try:
        data = controller.read_json(path)
        if not isinstance(data, dict) or type(data.get("automatic")) is not bool:
            raise ValueError
        if data.get("scope") != anchor(root):
            return off
        if (data["automatic"] or data.get("task") is not None) and not all(
            isinstance(data.get(k), str) and re.fullmatch("[0-9a-f]{32}", data[k])
            for k in ("task", "epoch")
        ):
            raise ValueError
        return data
    except (OSError, ValueError):
        return {
            **off,
            "warning": "委托记录损坏，已恢复逐题确认。请核对后重新选择模式。",
        }


def active():
    return status().get("automatic") is True


def ticket():
    data = status()
    return data.get("epoch") if data.get("automatic") else None


def check(epoch):
    if epoch and epoch != ticket():
        raise ValueError("全自动委托已结束或切换，已暂停。请逐项确认后续操作。")


def switch(action, root=None):
    if action in ON:
        action = "on"
    if action in OFF:
        action = "off"
    root = root or ROOT
    if action == "status":
        return status(root)
    if action not in ("on", "off", "end", "start"):
        raise ValueError("未知任务模式")
    local = root / ".eda-master/local"
    local.mkdir(parents=True, exist_ok=True)
    lock = local / "mode.lock"
    lock.mkdir()
    try:
        data = status(root)
        if action == "on":
            print(DANGER, file=sys.stderr)
            if data["automatic"]:
                return data
        data.pop("warning", None)
        if action == "start" or not data["task"]:
            data["task"] = uuid.uuid4().hex
        data.update(
            automatic=action == "on", scope=anchor(root), epoch=uuid.uuid4().hex
        )
        if action == "end":
            data["task"] = None
        save(local / "task-mode.json", data)
        return data
    finally:
        lock.rmdir()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__ + " " + DANGER)
    parser.add_argument(
        "action",
        choices=("start", "on", "off", "end", "status", *ON, *OFF),
        default="status",
        nargs="?",
    )
    result = switch(parser.parse_args().action)
    print(json.dumps({"warning": DANGER, **result}, ensure_ascii=False))
