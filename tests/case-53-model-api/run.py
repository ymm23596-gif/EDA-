"""全平台模拟报文，不读取真实密钥，不发出网络请求。"""

import json
import os
import secrets
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import model_api as api
from model_bench import challenge, grade
from model_tools import MODULES, answer, prompt, run_tool


def reject(fn):
    try:
        fn()
    except (ValueError, TypeError):
        return
    raise AssertionError("未拦截异常输入")


def run():
    assert len(MODULES) == 57 and {"S14","S20","M26","M28","S28"} <= set(MODULES)
    for m in MODULES:
        p = prompt(m, "测试")
        assert "最终成品可能不理想" in p and "测试" in p
    reject(lambda: prompt("../.env", "问"))
    data = {
        "choice": "标签画法+传统画法",
        "count": 4,
        "schematic_only": 1,
        "pcb_only": 1,
        "net_mismatch": 1,
        "can_import": False,
    }
    output = json.dumps(data, ensure_ascii=False)
    msg = {"type": "text", "text": output}
    samples = {
        "chat": {
            "choices": [
                {
                    "message": {"content": "<think>思考</think>" + output},
                    "finish_reason": "stop",
                }
            ]
        },
        "responses": {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": output}],
                }
            ],
        },
        "messages": {"stop_reason": "end_turn", "content": [{"type": "thinking"}, msg]},
        "gemini": {
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {"parts": [{"thought": True, "text": "ignore"}, msg]},
                }
            ]
        },
    }
    assert len(api.PROVIDERS) == 16
    with (
        patch.dict(os.environ, {}, clear=True),
        patch("http.client.HTTPSConnection") as https,
        patch("http.client.HTTPConnection") as http,
    ):
        reject(lambda: api.send("mimo", "m", "p"))
        assert not https.called
        os.environ["EDA_CUSTOM_BASE"] = "https://example.invalid/v1"
        for code, provider in api.PROVIDERS.items():
            mock_header_value = secrets.token_hex(16)
            if provider.key:
                os.environ[provider.key] = mock_header_value
            mock = http if code == "ollama" else https
            response = mock.return_value.getresponse.return_value
            response.status = 200
            ver = "modelVersion" if code == "gemini" else "model"
            response.read.return_value = json.dumps(
                {ver: "mock-v1", **samples[provider.protocol]}
            ).encode()
            text, reported = api.send(
                code,
                "mock",
                challenge(),
                "https://example.invalid/v1" if code == "custom" else None,
            )
            assert reported == "mock-v1" and grade(text)["passed"]
            call = mock.return_value.request.call_args
            hdr = call.kwargs["headers"]
            if provider.key:
                key = {"gemini": "x-goog-api-key", "claude": "x-api-key"}.get(
                    code, "Authorization"
                )
                assert (
                    hdr[key] == ("Bearer " if key == "Authorization" else "") + mock_header_value
                )
            else:
                assert "Authorization" not in hdr
            assert (
                mock_header_value not in call.args[1]
                and mock_header_value.encode() not in call.kwargs["body"]
            )
            body = json.loads(call.kwargs["body"])
            if code == "gemini":
                assert call.args[1].endswith("/mock:generateContent")
                assert body["contents"][0]["parts"][0]["text"] == challenge()
            elif code == "openai":
                assert body["input"] == challenge() and not body["store"]
            else:
                assert (
                    body["messages"][0]["content"] == challenge()
                    and body["model"] == "mock"
                )
        for status in (302, 401, 403, 429, 500):
            response.status = status
            reject(lambda: api.send("qwen", "mock", "prompt"))
        response.status = 200
        for raw in (
            b"fixture-only-qwen",
            b"{}",
            b"x" * (api.LIMIT + 1),
            b'{"a":1,"a":2}',
        ):
            response.read.return_value = raw
            reject(lambda: api.send("qwen", "mock", "prompt"))
    for url in [
        "http://example.org",
        "https://user@host",
        "https://example.org/?key=A",
        "file:///tmp",
        "https://host/../x",
    ]:
        reject(lambda u=url: api.endpoint("custom", "model", u))
    reject(lambda: api.endpoint("openai", "model", "https://example.org"))
    assert api.endpoint("custom", "model", "http://127.0.0.1:8888/v1").endswith(
        "/v1/chat/completions"
    )
    assert not grade(json.dumps({**data, "count": 3}))["passed"]
    reject(lambda: grade(json.dumps({**data, "can_import": 0})))
    reject(lambda: grade(json.dumps({**data, "passed": True})))
    result = {
        "tool": "bom",
        "arguments": {"csv": "位号,数量\nR1,1"},
        "summary": "核对数量",
        "questions": ["下一步？"],
    }
    assert answer(json.dumps(result))["local_result"]["refs"] == ["R1"]
    reject(lambda: answer(json.dumps({**result, "command": "write"})))
    reject(lambda: answer(json.dumps({**result, "tool": "invoke"})))
    reject(lambda: run_tool("bom", {"csv": "位号,数量\nR1,2"}))
    assert (
        run_tool(
            "impedance",
            {
                "model": "microstrip",
                "dk": 4.2,
                "width": 0.2,
                "copper": 0.035,
                "height": 0.15,
                "mask": 3,
            },
        )["ohm"]
        > 0
    )
    return {
        "passed": True,
        "scope": "离线模拟，不计作厂商实测",
        "routes": len(api.PROVIDERS),
        "protocols": len(samples),
        "modules": len(MODULES),
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
