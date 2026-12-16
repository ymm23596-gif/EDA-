"""离线验证诊断隔离和故障清理，真实联调在 doctor --self-test 单独运行。"""

import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from m01 import probe
from m01_check import temporary


def run():
    for bridge in (
        {"connected": False},
        {"connected": True, "versionMatch": False},
        {"connected": True, "versionMatch": True, "resultChannel": False},
    ):
        with patch("m01.query", return_value=bridge) as q:
            assert probe("test")["ready"] is False
            assert q.call_count == 1
    results = []
    for mode in ("normal", "user", "project", "bad_echo", "library_error", "close_error"):
        current = [{"sessionId": "old", "origin": "user", "status": "alive", "headless": False}]
        closed = []

        def invoke(_, *args):
            if args[:2] == ("session", "list"):
                return current
            if args[0] == "open":
                if mode == "user":
                    return {"sessionId": "old"}
                current.append(
                    {
                        "sessionId": "new",
                        "origin": "cli",
                        "status": "alive",
                        "headless": True,
                        "path": "x" if mode == "project" else "",
                    }
                )
                return {"sessionId": "new"}
            if args[0] == "invoke":
                assert args[2] == "new"
                return {"echo": json.loads(args[-1])["echo"], "empty": mode != "bad_echo"}
            assert args[:2] == ("session", "close") and args[3] == "new"
            closed.append("new")
            if mode != "close_error":
                current.pop()
            return True

        with (
            patch("m01_check.query", side_effect=invoke),
            patch(
                "m02.library_search",
                return_value={"candidates": [dict(uuid="u", symbol="s", footprint="f")]},
                side_effect=ValueError if mode == "library_error" else None,
            ),
        ):
            try:
                result = temporary("test")
                assert mode == "normal" and result["symbol_and_footprint"] == 1
            except ValueError:
                assert mode != "normal"
            assert closed == ([] if mode in ("user", "project") else ["new"])
            assert current[0]["status"] == "alive"
            results.append(mode)
    return {"bridge_blocks": 3, "session_checks": results, "scope": "离线模拟，未连接客户端"}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
