"""本机模型对照和最小化出站数据。测试只使用合成输入。"""

import json
import os
import sys
from copy import deepcopy
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import model_api as api
import model_compare as batch
from eda_ai import doctor, target
from model_bench import challenge, expected
from model_review import review


def reject(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("未拦截异常")


def run():
    url = "https://example.invalid/v1"
    with (
        patch.dict(
            os.environ,
            {"EDA_CUSTOM_KEY": "fixture-secret", "EDA_CUSTOM_BASE": url},
            clear=True,
        ),
        patch("http.client.HTTPSConnection") as conn,
    ):
        assert (
            api.endpoint("custom", "id", url + "/chat/completions/")
            == url + "/chat/completions"
        )
        reject(lambda: api.send("custom", "id", "prompt", url + "/other"))
        assert not conn.called and "fixture-secret" not in json.dumps(
            doctor("custom", url)
        )
        assert not api.readiness("claude")["ready"]
        response = conn.return_value.getresponse.return_value
        response.status = 200
        for reason in [None, "length", "tool_calls"]:
            response.read.return_value = json.dumps(
                {"choices": [{"finish_reason": reason, "message": {"content": "text"}}]}
            ).encode()
            reject(lambda: api.send("custom", "id", "prompt", url))
        response.read.return_value = json.dumps(
            {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": [
                                {"type": "text", "text": "一"},
                                {"type": "text", "text": "二"},
                            ]
                        },
                    }
                ]
            }
        ).encode()
        assert api.send("custom", "id", "prompt", url) == ("一二", None)
        response.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"fixture-\\u0073ecret"}}]}'
        reject(lambda: api.send("custom", "id", "prompt", url))
        for protocol, reply in (
            (
                "messages",
                {"stop_reason": "end_turn", "content": [{"type": "tool_use"}]},
            ),
            (
                "responses",
                {"status": "completed", "output": [{"type": "function_call"}]},
            ),
            ("gemini", {"candidates": [{"finishReason": "MAX_TOKENS"}]}),
        ):
            reject(lambda p=protocol, d=reply: api.parse_reply(p, d))
    safe = review("bom", "位号,数量,型号\nSECRET_A,1,SECRET_B\n")
    other = review(
        "pins",
        json.dumps(
            {
                "schematic": {"SECRET_X": {"1": "SECRET_net"}},
                "pcb": {"SECRET_X": {"1": "SECRET_new"}},
            }
        ),
    )
    assert (
        safe["metrics"] == {"独立位号数": 1} and other["metrics"]["同端点异网数"] == 1
    )
    assert "SECRET" not in json.dumps([safe, other])
    reject(lambda: review("bom", "位号,数量\nD1,2"))
    items = [
        target(v)
        for v in (
            "MiniMax=a",
            "Space-Bunny=b",
            "MiMo=c",
            "step5=d",
            "Claude=e",
            "ollama=f",
        )
    ]
    barrier = Barrier(2, timeout=5)

    def fake(p, m, q, base, timeout):
        assert q == challenge() and timeout == 25
        if m in ("a", "b"):
            barrier.wait()
        if m == "c":
            raise api.ModelError("http_429", "限流")
        return json.dumps({**expected(), "count": 8 if m == "d" else 4}), m

    with (
        patch.dict(
            os.environ,
            {api.PROVIDERS[p].key: "fixture" for p, m in items[:4]},
            clear=True,
        ),
        patch("model_compare.send", side_effect=fake) as request,
    ):
        preview = batch.compare(items, None, False, 2, 25)
        assert not request.called and preview["max_requests"] == 5
        reject(
            lambda: batch.compare(
                [target("openai=x"), target("ChatGPT=x")], None, True, 2, 25
            )
        )
        assert not request.called
        report = batch.compare(items, None, True, 2, 25)
        assert request.call_count == 5
    assert [r["status"] for r in report["results"]] == [
        "pass",
        "pass",
        "failed",
        "wrong",
        "skipped",
        "pass",
    ]
    assert (
        report["summary"]["pending_vendor_review"] == ["minimax"]
        and report["summary"]["unconfirmed_identity"] == 1
    )
    assert batch.verify(report)["consistent"]
    for i in range(5):
        changed = deepcopy(report)
        if i == 0:
            changed["engine"] = "other"
        if i == 1:
            changed["results"][0]["grade"]["answer"]["count"] = 9
        if i == 2:
            changed["results"][0]["grade"]["passed"] = 1
        if i == 3:
            changed["summary"]["pass"] = 12
        if i == 4:
            changed["sample_sha256"] = "old"
        reject(lambda r=changed: batch.verify(r))
    return {
        "passed": True,
        "scope": "离线模拟，未计入厂商",
        "targets": 6,
        "altered_reports_blocked": 5,
        "aggregate_only": True,
        "credential_binding": True,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
