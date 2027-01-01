"""合成样板匹配、授权失效、会话边界与本机模型协议。"""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from http.server import HTTPServer, BaseHTTPRequestHandler
import threading

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import desktop_engine as de
import eda_agent as agent
import eda_native as native


def block(call, *args):
    try:
        call(*args)
    except (OSError, ValueError):
        return
    raise AssertionError("应拒绝")


with TemporaryDirectory(dir=de.workspace(ROOT)) as tmp:
    root = Path(tmp)
    d = root / "projects" / "STM32F103C8T6" / "STM32F103C8T6"
    d.mkdir(parents=True)
    board = d / (d.name + ".eprj3")
    board.write_bytes(b"test")
    source = root / "projects/STM32"
    source.mkdir()
    spec = {
        "chip": "C8T6",
        "parts": {
            k: {"ref": k, "page": n, "nets": {"1": "A", "2": "GND"}}
            for n, k in enumerate(("R1", "R2"))
        },
    }
    (source / "C8T6.json").write_text(json.dumps(spec), encoding="utf8")
    with patch.object(native, "ROOT", root):
        out = native.preview("C8T6", "标签画法")
        block(native.execute, "C8T6", out["approval"], "传统画法")
        board.write_bytes(b"changed")
        block(native.execute, "C8T6", out["approval"], "标签画法")
        block(native.preview, "../../")
        assert native.preview("C8T6")["style"] is None
        assert native.preview("C8T6", "随便")["warning"]

    def session(path):
        return {"origin": "cli", "status": "alive", "path": str(path)}

    copy = root / ".local" / "demo"
    copy.mkdir(parents=True)
    test = copy / "demo.eprj3"
    test.write_bytes(b"input")
    rows = {"a": session(test), "b": session(test), "c": session(board)}
    assert de.bind_sessions(rows, "a", "b", root) == test
    block(de.bind_sessions, rows, "a", "c", root)
    rows["b"]["origin"] = "user"
    block(de.bind_sessions, rows, "a", "b", root)
    block(de.local_copy, copy / ".." / "demo" / "demo.eprj3", root)

seen = []


class Local(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append((self.path, self.headers.get("Authorization"), data))
        payload = json.dumps(
            {
                "model": "test-local",
                "choices": [
                    {
                        "message": {"content": agent.pretty(agent.SAMPLE)},
                        "finish_reason": "stop",
                    }
                ],
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


with HTTPServer(("127.0.0.1", 0), Local) as server:
    server.timeout = 5
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    job = de.model_job(
        "custom",
        "demo",
        "http://127.0.0.1:" + str(server.server_port) + "/v1",
        "LOCAL_TEST",
        "M01",
    )
    assert not seen
    result = de.request(job, "test-secret-only")
    thread.join(6)
    assert len(seen) == 1 and seen[0][:2] == (
        "/v1/chat/completions",
        "Bearer test-secret-only",
    )
    assert "LOCAL_TEST" in str(seen[0][2]) and "test-secret-only" not in str(seen[0][2])
    assert result["proposal"]["local_result"]["net_mismatch"] == 0
    block(de.request, job, "LOCAL_TEST")
    block(de.model_job, "custom", "demo", "http://example.org", "x", "M01")
print(json.dumps({"passed": True, "real_board": False, "model": "local-http-fixture"}))
