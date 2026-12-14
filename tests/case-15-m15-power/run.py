"""可离线复跑的 M15 门禁回归。"""

import json
import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from m05 import prerequisites
from m15 import CASE, assess, read_json, render
from m15_spice import deck, discover, simulate


def run():
    s = read_json(CASE / "upstream.json")
    p = read_json(CASE / "power.json")
    r = assess(s, p)
    assert r["review_ready"] and not prerequisites(s["schematic"], r)
    assert prerequisites(s["schematic"], dict(r, fingerprint="old"))
    assert prerequisites(s["schematic"], dict(r, data_kind="project"))
    assert r["rails"]["3V3"]["dependencies"] == ["5V"]
    assert len(r["handoff"]["M06"]) == 4 and r["rails"]["5V"]["max_a"] > 1.2
    for trials in r["records"].values():
        assert (
            len(trials) == 2
            and "负载阶跃跌落" in trials[0]["failures"]
            and not trials[1]["failures"]
        )
        assert all(len(t["rows"]) == 17 and t["evidence"] == "解析估算" for t in trials)
    assert "ngspice" not in render(r)
    rejected = []

    def block(name, change, expected):
        state, plan = deepcopy(s), deepcopy(p)
        change(state, plan)
        try:
            result = assess(state, plan)
        except ValueError as err:
            assert expected in str(err), err
        else:
            assert (
                not result["review_ready"]
                and result["handoff"] is None
                and expected in str(result["issues"])
            )
            assert prerequisites(state["schematic"], result)
        rejected.append(name)

    block("旧版", lambda s, p: p.update(fingerprint="old"), "版本")
    block("ERC", lambda s, p: s["schematic"]["erc"].update(errors=1), "放行")
    block("手册", lambda s, p: s["manual_review"].update(review_ready=False), "放行")
    block(
        "PGOOD 死锁",
        lambda s, p: s["schematic"]["handoff"]["pin_nets"]["U1"].update({"3": "PG2"}),
        "cycle",
    )
    block(
        "未覆盖电源",
        lambda s, p: s["schematic"]["handoff"]["networks"].update(
            aux={"kind": "power"}
        ),
        "未覆盖",
    )
    for k, v, why in [
        ("deadline_ms", 0.5, "超时"),
        ("reverse_blocked", False, "倒灌"),
        ("isat_a", 1, "饱和"),
        ("tj_max_c", 45, "结温"),
        ("fitted", 0, "回填"),
        ("max_drop_mv", 5, "跌落"),
        ("max_recovery_us", 1, "恢复"),
        ("short_max_a", 2, "限流"),
    ]:
        block(why, lambda s, p, k=k, v=v: p["stages"][0].update({k: v}), why)
    block(
        "环路",
        lambda s, p: p["stages"][0]["options"][1]["loop"].update(
            rc_ohm_nf=[[15915, 100], [12500, 10]]
        ),
        "相位",
    )
    missing = deepcopy(p)
    for a in missing["stages"]:
        del a["model"]
    fallback = assess(s, missing, ("invalid", "invalid"))
    assert fallback["missing_models"] == ["U1", "U2"]
    light = deepcopy(s)
    light["rigor_level"] = light["schematic"]["handoff"]["rigor_level"] = "L1"
    l1 = assess(light, p, ("invalid", "invalid"))
    assert l1["review_ready"] and not l1["records"]
    return {
        "来源": "离线解析回归",
        "时序": list(r["rails"]),
        "每方案工况数": 17,
        "异常拦截": rejected,
        "缺模型回退": fallback["missing_models"],
        "L1仿真": False,
    }


if __name__ == "__main__":
    if "--spice" in sys.argv:
        tool = discover()
        if not tool:
            raise SystemExit("没有 ngspice，未运行仿真测试")
        wave = simulate(tool, deck(5, 0.5, 0.1, 0.0001, 0.01, 3, 100, 100, 16000))
        assert (
            60 < wave["phase_deg"] < 63
            and 20 < wave["drop_mv"] < 23
            and abs(wave["short_a"] - 3) < 0.01
        )
        assert abs(wave["restart_v"] - 5) < 0.01
        print(json.dumps(wave, indent=2))
    else:
        print(json.dumps(run(), ensure_ascii=False, indent=2))
