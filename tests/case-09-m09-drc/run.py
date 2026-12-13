"""模拟几何每轮重算，逐项验证门禁、故障处理与黑名单。"""

import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from m01 import knowledge
from m09 import (
    Fixture,
    Native,
    add_type,
    assess,
    catalog,
    close_loop,
    file_ok,
    gate,
    identifier,
    read_json,
    report,
)


def main():
    upstream = read_json(CASE.parent / "case-08-m08-finishing/实际输出/结果.json")["fixture"]
    record = read_json(CASE / "review.json")

    def run(r=None, level="L2", erc=None, **kwargs):
        u = deepcopy(upstream)
        r = r or record
        s = u["handoff"]["M09"]
        s["rigor_level"] = level
        return assess(u, r, Fixture(s, r["model"]), erc or [], **kwargs)

    good = run(teach=True)
    assert good["review_ready"] and len(good["checks"]) == 51
    assert list(map(len, good["rounds"])) == [2, 1, 0] and len(good["teaching"]) == 2
    assert good["handoff"]["M12"]["risks"] == upstream["handoff"]["M09"]["risks"] + record["risks"]
    assert "病因解析卡" in report(good) and "丝印压焊盘" in good["blacklist_types"]
    assert not run()["teaching"] and len(catalog()[1]) == 12
    blocked = {}
    for k in good["checks"]:
        r = deepcopy(record)
        del r["checks"][k]
        out = run(r)
        assert (
            not out["confirmation"]
            and out["checks"][k]["status"] == "pending"
            and out["handoff"] is None
        )
        blocked[k] = out["issues"][0]
    assert len(run(level="L1")["checks"]) == 21 and len(run(level="L3")["checks"]) == 51
    r = deepcopy(record)
    r["high_voltage"] = True
    assert not run(r)["review_ready"]
    r["checks"]["4.7"].update(
        status="pass", details=dict.fromkeys(["隔离带", "爬电", "保护地", "安规器件"], "模拟依据")
    )
    assert run(r)["review_ready"]
    del r["checks"]["4.7"]["details"]["爬电"]
    assert not run(r)["review_ready"]
    r = deepcopy(record)
    del r["checks"]["4.10"]["files"]["BOM"]
    assert not run(r)["review_ready"]
    w = {"type": "warn", "message": "模拟 ERC 警告"}
    assert len(run(erc=[w])["erc"]["warnings"]) == 1
    r = deepcopy(record)
    r["erc_confirmations"] = {identifier(w): "模拟逐条确认"}
    ack = run(r, erc=[w])
    assert not ack["review_ready"] and ack["erc"]["warnings"][0]["confirmation"]
    assert run(r, prior_erc=[w])["review_ready"]
    assert not run(prior_erc=[w])["review_ready"]
    assert not run(erc=[{"type": "fatalError"}])["confirmation"]
    assert not run(erc=[{"type": "unexpected"}])["confirmation"]
    assert not run(final_check=lambda: False)["confirmation"]
    r = deepcopy(record)
    r["model"]["other_errors"] = [{"rule": "模拟未知错误", "xy": [7, 8]}]
    unknown = run(r)
    assert unknown["drc_count"] == 1 and unknown["handoff"] is None
    assert unknown["rounds"][-1] == r["model"]["other_errors"]

    class Stalled:
        def scan(self):
            return ["重复错误"]

        def repair(self, error):
            return {"type": "模拟", "location": "位置", "cause": "模拟", "before": 1, "after": 1}

    assert len(close_loop(Stalled())[0]) == 2
    try:
        gate(upstream, dict(record, finish_digest="stale"))
    except ValueError:
        pass
    else:
        raise AssertionError("旧版被接受")
    with TemporaryDirectory(dir=CASE) as tmp:
        root = Path(tmp)
        for _ in range(2):
            run(remember=lambda n: add_type(root, n))
        assert [r["content"] for r in knowledge(root, "list", "blacklist")] == ["丝印压焊盘"]
        evidence = root / "mock.txt"
        evidence.write_bytes(b"test")
        import hashlib

        ref = {"path": "mock.txt", "sha256": hashlib.sha256(b"test").hexdigest()}
        assert file_ok(root, ref)
        evidence.write_bytes(b"changed")
        assert not file_ok(root, ref) and not file_ok(root, dict(ref, path="../mock.txt"))
    s = deepcopy(upstream["handoff"]["M09"])
    s["silk"][0]["native"] = [3, "U1", 12, 22, 1, 0.2, False]
    item = {"id": "sim-1", "layer": 3, "text": "U1", "mirror": False, "xy": [10, 20], "locked": False}
    raw = {"rule": "mask", "id": "sim-1"}
    with (
        patch("m09_eda.check_session"),
        patch(
            "m09_eda.query",
            side_effect=[
                {"errors": [raw], "items": [item]},
                {"retained": True},
                {"errors": [], "items": []},
            ],
        ) as mocked,
    ):
        rounds, fixes = close_loop(Native("mock", "demo", s))
        assert list(map(len, rounds)) == [1, 0] and len(fixes) == 1 and mocked.call_count == 3
    with (
        patch("m09_eda.check_session"),
        patch("m09_eda.query", return_value={"errors": [raw], "items": [dict(item, locked=True)]}),
    ):
        assert not close_loop(Native("mock", "demo", s))[1]
    return {
        "fixture": good,
        "missing_items": blocked,
        "unresolved": unknown["rounds"][-1],
        "confirmed_warning": ack["erc"],
    }


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2, allow_nan=False))
