"""离线任务的创建、提交、重新读取与跨任务隔离。"""

from contextlib import redirect_stdout
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import file_exchange as fx


def reject(fn, *args):
    try:
        fn(*args)
    except (ValueError, OSError):
        return
    raise AssertionError(f"{fn.__name__} 未拒绝异常的协作输入")


def cli(*args, body=""):
    with (
        patch.object(sys, "argv", ["file_exchange", *args]),
        patch.object(sys, "stdin", StringIO(body)),
        redirect_stdout(StringIO()) as result,
    ):
        fx.main()
    return result.getvalue()


evidence = {
    "board": "ESP32 文件协作自测",
    "stage": "M04",
    "summary": "仅验证传输，未操作工程",
    "checks": [{"item": "ERC", "result": "未执行", "source": "没有原生检查记录"}],
    "risks": ["待核查原理图"],
}

with (
    TemporaryDirectory(dir=ROOT) as tmp,
    patch.object(fx, "ROOT", Path(tmp)),
    patch("model_api.send", side_effect=AssertionError("禁止在线模型请求")),
    patch("eda_native.execute", side_effect=AssertionError("禁止工程调用")),
    patch("subprocess.Popen", side_effect=AssertionError("禁止调用脚本")),
):
    assert fx.list_tasks() == []
    for key in ("..", "..\\user", "M04", None, "A" * 8192):
        reject(fx.load, key)
    for module, task in [
        ("M99", "test"),
        ("M01", " "),
        ("M02", "a" * 12001),
        ("M04", "bad\0text"),
    ]:
        reject(fx.create, module, task)
    job = json.loads(cli("create", "M01", body="\ufeffESP32 文件协作自测\n"))
    first = job["id"]
    assert job["status"] == "pending" and fx.load(first) == job
    path = Path(tmp) / job["path"]
    assert path.parent == Path(tmp) / ".local/exchange"
    assert first in job["instruction"] and first in (path / "README.md").read_text(
        "utf8"
    )
    assert "ESP32 文件协作自测" in cli("prompt", first)
    assert json.loads(cli("progress",first,"1","4","M04","图页已核对"))["percent"]==25
    assert fx.load(first)["progress"]["done"]==1
    reject(fx.progress,first,0,4,"M04","倒退")
    reject(fx.progress,first,1,2,"M04","替换计划")
    reject(fx.progress,first,5,4,"M04","虚报")
    reject(fx.progress,first,True,4,"M04","类型")
    assert fx.progress(first,1,4,"M04","受阻，等待确认")["percent"]==25
    for invalid in (
        {"proposal": fx.agent.DEMO},
        {"proposal": dict(fx.agent.SAMPLE, tool="shell")},
        {"proposal": fx.agent.SAMPLE, "evidence": evidence},
        {"evidence": dict(evidence, checks=[])},
        {"evidence": dict(evidence, checks=[{"item": "ERC", "result": "0"}])},
        {"evidence": dict(evidence, stage="M99")},
        {"evidence": dict(evidence, approved=True)},
    ):
        reject(fx.respond, first, invalid)
    assert not (path / fx.RESPONSE).exists()
    reply = json.loads(cli("respond", first, body=json.dumps({"evidence": evidence})))
    assert reply["evidence"] == evidence and reply["status"] == "evidence"
    reject(fx.respond, first, {"proposal": fx.agent.SAMPLE})
    assert json.loads(cli("load", first)) == reply
    reject(fx.progress,first,2,4,"M04","已终结")

    second = fx.create("M04", "请复核逐脚连接")
    out = Path(tmp) / second["path"] / fx.RESPONSE
    payload = {"proposal": fx.agent.SAMPLE}

    def once(i):
        try:
            return fx.respond(second["id"], payload)
        except ValueError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        submissions = list(pool.map(once, range(2)))
    assert submissions.count(None) == 1
    check = fx.load(second["id"])
    assert check["review"]["local_result"]["net_mismatch"] == 0
    assert check["status"] == "proposal"
    assert sorted(row["status"] for row in json.loads(cli("list"))) == [
        "received",
        "received",
    ]
    assert (
        fx.respond(
            fx.create("M04", "使用 C8T6 样板")["id"], {"proposal": fx.agent.DEMO}
        )["review"]["tool"]
        == "redraw"
    )

    saved = out.read_bytes()
    corrupted = json.loads(saved)
    corrupted["request_sha256"] = "0" * 64
    for replacement in (
        json.dumps(corrupted).encode(),
        (path / fx.RESPONSE).read_bytes(),
        b'{"id":"x","id":"x"}',
        b"{",
        b"x" * (fx.LIMIT + 1),
    ):
        out.write_bytes(replacement)
        reject(fx.load, second["id"])
    out.write_bytes(saved)
    other = Path(tmp) / "hardlink"
    os.link(out, other)
    reject(fx.load, second["id"])
    source = path / fx.REQUEST
    source.write_text(
        json.dumps(dict(json.loads(source.read_bytes()), task="需求已修改")),
        encoding="utf8",
    )
    reject(fx.load, first)
    assert first not in [r["id"] for r in fx.list_tasks()]

print(json.dumps({"passed": True, "online_calls": 0, "eda_writes": 0}))
