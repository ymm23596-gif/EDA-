"""本地模拟微信事件、GA、共享锁与服务配置，不连接真实通道。"""

import json
import re
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from m11 import jsonfile, read_json
from m13 import execute
from m13_deploy import render
from m13_runtime import (
    LABEL,
    binding,
    capture,
    command,
    plan,
    stage_context,
    store,
    writer,
)


@patch.dict("os.environ", {"EDA_SHARED_LOCK": ""})
def run():
    denied = []

    def reject(name, fn):
        try:
            fn()
        except ValueError:
            denied.append(name)
        else:
            raise AssertionError(name)

    units = render("/srv/eda", "operator", "/usr/bin/python3")
    for service in ("eda-client", "bridge", "clawbot"):
        body = units[service + ".service"]
        assert (
            "Restart=on-failure" in body
            and "StartLimitBurst=4" in body
            and "OnFailure=" in body
        )
    assert "--bind loopback --auth token" in units["clawbot.service"]
    assert "-nolisten tcp" in units["eda-client.service"]
    reject("服务用户", lambda: render("/srv/eda", "root", "/usr/bin/python3"))
    with TemporaryDirectory(dir=CASE) as tmp:
        root = Path(tmp)
        local = root / ".eda-master/local/m13"
        local.mkdir(parents=True)
        (root / "src").mkdir()
        (root / "src/m12.py").write_text("pass")
        (root / ".eda-master/handoff.md").write_text(
            "M12 当前\n\nM09 历史", encoding="utf8"
        )
        jsonfile(root / ".eda-master/state.json", {"stage": "demo"})
        request = read_json(CASE / "plan.json")
        job = local / "plan.json"
        jsonfile(job, request)
        assert stage_context(root, "M12") == {
            "state": {"stage": "demo"},
            "handoff": "M12 当前",
        }
        credentials = {
            "token": secrets.token_hex(32),
            "account": "demo",
            "sender": "mock",
        }

        def send(text, **kwargs):
            event = dict(credentials, channel="openclaw-weixin", text=text)
            return command(dict(event, **kwargs), credentials, root)

        def challenge():
            reply = send("触发流水线")
            assert "⭐" in reply and all(k in reply for k in "ABCD")
            return "确认 " + re.search(r"确认 ([a-f0-9]+)", reply)[1] + " A"

        reject("错误令牌", lambda: send("查状态", token="bad"))
        reject("未授权发送方", lambda: send("截图", sender="unknown"))
        reject("跨账号", lambda: send("截图", account="unknown"))
        reject("非微信", lambda: send("截图", channel="other"))
        reject("非白名单", lambda: send("运行任意指令"))
        reject("未请求截图", lambda: capture(local, None))
        with store(local) as data:
            assert "job" not in data and "capture" not in data
        code = send("查状态").split()[-1]
        assert "通过" in send("查状态 " + code)
        reject("回执重放", lambda: send("查状态 " + code))
        action = challenge()
        with store(local) as data:
            assert "job" not in data
        first = binding(root)
        jsonfile(job, dict(request, version="demo-2"))
        assert first != binding(root)
        reject("版本变化", lambda: send(action))
        action = challenge()
        with patch("m13_runtime.time.time", return_value=10**12):
            reject("过期确认", lambda: send(action))
        assert "取消" in send(challenge()[:-1] + "C")
        action = challenge()
        assert "已确认" in send(action)
        with store(local) as data:
            stamp = data.pop("job")
        reject("二次确认", lambda: send(action))
        with writer(local):
            reject("并发占用", lambda: execute(root, stamp, print))
        progress = []
        with (
            patch("m12.audit", return_value={"scope": "fixture"}),
            patch("m13.subprocess.run") as mock,
        ):
            execute(root, stamp, progress.append)
            execute(root, stamp, progress.append)
            assert mock.call_count == 1
            send("暂停")
            assert execute(root, stamp, progress.append) == "已暂停"
        send("截图")
        with store(local) as data:
            assert data.pop("capture") is True

        def fake_import(argv, **kwargs):
            if argv[0] == "import":
                Path(argv[-1]).write_bytes(b"\x89PNG\r\n\x1a\n")

        with patch("m13_runtime.subprocess.run", side_effect=fake_import), patch("m13_runtime.datetime") as clock:
            clock.now.return_value.strftime.return_value = "20261214T000000000000Z"
            for window, crop in (
                ("root", None),
                ("0x100", None),
                ("root", "800x600+10+10"),
            ):
                assert capture(local, "用户指令", window, crop)["purpose"] == LABEL
            assert len(list((local / "screens").glob("*/Manifest.json"))) == 3
        reject("非法裁剪", lambda: capture(local, "用户指令", crop=".."))
        request["stages"][0]["inputs"] = ["../escape.json"]
        jsonfile(job, request)
        reject("输入越界", lambda: plan(root))
    return {
        "data_kind": "fixture",
        "三守护定义": "通过",
        "通道": "模拟回执通过",
        "拦截": denied,
        "进度": progress,
        "截图": "三种模拟调用，" + LABEL,
        "实际服务器": "待验证",
        "实际微信": "待验证",
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
