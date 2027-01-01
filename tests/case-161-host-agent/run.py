"""宿主桥接与一次性模型凭据。全程离线。"""

import sys
import json
import os
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import eda_agent as agent
import model_api as api


def reject(f, *args, **kwargs):
    try:
        f(*args, **kwargs)
    except ValueError:
        return
    raise AssertionError("未拒绝无效输入")


with patch.object(api, "send", side_effect=AssertionError("宿主不得调用 API")):
    assert agent.setup()["model_requests"] == 0
    assert len(agent.catalog()) == 100 and agent.catalog(["M04"])[0]["code"] == "M04"
    assert "redraw" in agent.prompt("M04", "样板")
    assert agent.review(agent.pretty(agent.SAMPLE))["local_result"]["net_mismatch"] == 0
    assert (
        "待电脑端确认"
        in agent.review(agent.pretty(agent.DEMO))["local_result"]["status"]
    )
    for changes in [
        {"chip": "../test"},
        {"style": "其它"},
        {"approve": True},
        {"path": "other"},
    ]:
        reject(
            agent.review,
            agent.pretty(
                dict(agent.DEMO, arguments={**agent.DEMO["arguments"], **changes})
            ),
        )
    reject(agent.review, agent.pretty(dict(agent.DEMO, questions=["待确认"])))
    reject(agent.review, agent.pretty(dict(agent.DEMO, tool="shell")))
    reject(agent.review, '{"tool":"none","tool":"redraw"}')

with patch.dict(os.environ, {"OPENAI_API_KEY": "original"}):
    token = (api.endpoint("openai", "check"), "session-test")
    assert api.credential("openai", session=token) == "session-test"
    assert api.credential("openai") == "original"
    reject(api.credential, "deepseek", session=token)
    reject(api.credential, "custom", "https://other.example", session=token)
    reject(api.credential, "ollama", session=token)
    reject(api.credential, "openai", session=(token[0], "wrong\n"))
print(json.dumps(dict(passed=True, components=100, online_calls=0)))
