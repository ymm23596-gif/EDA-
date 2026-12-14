"""S2 合成输入回归，无仪器或硬件交互。"""

import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import s2
from s2 import CASE, advice, baseline, guard, inspect, key, load, release, triggers


def run():
    data = load(CASE / "input.json")

    def evaluate(d):
        return inspect(d["state"], d["profile"], d["layout"], d["routing"])

    good = evaluate(data)
    assert good["ready"] and not good["certified"] and good["lab"] == "未验证"
    assert (
        good["metrics"][0]["gap_mm"] == 1
        and good["metrics"][1]["projected_gap_mm"] == 11.8
    )
    assert len(good["triggers"]) == 4 and not triggers({"rigor_level": "L2"})
    assert triggers({"rigor_level": "L3"}) == ["L3"]
    assert triggers({"emc_certification": True}) == ["EMC认证"]
    assert triggers({"requirements_baseline": ["EMC 认证"]}) == ["EMC认证"]
    assert triggers({"requirements_baseline": ["CAN 接口"]}) == ["接口"]
    assert triggers({"pcb_preflight": {"high_speed": True}}) == ["高速"]
    assert [len(advice(f, [])) for f in (29, 30, 100, 101, 200, 201)] == [
        0,
        1,
        1,
        1,
        1,
        2,
    ]
    rejected = []

    def reject(name, call):
        try:
            r = call()
        except ValueError:
            pass
        else:
            assert r and not r["ready"], name
        rejected.append(name)

    for path, v in [
        ("profile.noise", ""),
        ("profile.return_path", ""),
        ("profile.tolerance", ""),
        ("profile.risks.晶振", ""),
        ("profile.suppression", ""),
        ("profile.conducted", ""),
        ("profile.radiated", ""),
        ("profile.immunity", ""),
        ("profile.test_plan", ""),
        ("profile.zone_min_mm", 11),
        ("profile.derating.0.load", 0.801),
        ("profile.derating.0.policy", "80%"),
        ("profile.foot_count", 3),
        ("profile.hf_review", ""),
        ("profile.earthed", False),
        ("profile.seam_mm", 60),
        ("profile.ports", []),
        ("profile.ports.0.pigtail", True),
        ("profile.ports.0.termination", "尾线"),
        ("profile.ports.0.values.串阻Ω", 0),
        ("profile.ports.0.filters.0.max_mm", 0.9),
        ("profile.ports.0.filters.0.before", "CLEAN"),
        ("profile.fingerprint", "old"),
        ("routing.routes.CLEAN.tracks.0.a", [4, 5]),
        ("routing.routes.SENSE.tracks.0.a", [19, 7]),
    ]:
        d = deepcopy(data)
        obj = d
        *parts, k = path.split(".")
        for part in parts:
            obj = obj[int(part) if part.isdigit() else part]
        obj[k] = v
        reject(path, lambda d=d: evaluate(d))
    d = deepcopy(data)
    d["routing"]["routes"]["SENSE"]["tracks"][0]["a"] = [19, 7]
    d["profile"]["sensitive"][0].update(
        ground_isolation=True, copper_ref="模拟地铜复核"
    )
    assert evaluate(d)["ready"]
    for kind in ("AC/DC", "电机", "RS485", "电源输入"):
        d = deepcopy(data)
        port = d["profile"]["ports"][0]
        port.update(kind=kind, values=dict(s2.PROFILES[kind]), y1_pe_mm=3.1)
        assert evaluate(d)["ready"]
        if kind == "AC/DC":
            port["y1_pe_mm"] = 3
        else:
            port["values"] = {}
        reject(kind, lambda d=d: evaluate(d))
    with TemporaryDirectory(dir=CASE) as tmp, patch.object(s2, "ROOT", Path(tmp)):
        state = data["state"]
        layout = data["layout"]
        routing = data["routing"]
        profile = data["profile"]
        for row in (state["pcb_preflight"], layout, routing, profile):
            row["data_kind"] = "project"
        path = Path(tmp) / "projects/emc.json"
        path.parent.mkdir()
        path.write_text(json.dumps(profile), encoding="utf8")
        reject("未登记", lambda: guard(state, 6, layout))
        state["s2"] = {
            "file": "projects/emc.json",
            "digest": key(profile),
            "baseline": baseline(state),
        }
        state["layout"] = {"S2": guard(state, 6, layout)}
        state["routing"] = {"S2": guard(state, 7, routing)}
        assert release(state)["ready"] and guard(state, 7, routing, layout)["ready"]
        path.write_text(json.dumps(dict(profile, seam_mm=80)), encoding="utf8")
        reject("发布资料已改动", lambda: release(state))
        state["requirements_baseline"].append("REQ2")
        reject("旧需求", lambda: guard(state, 6, layout))
    return {
        "来源": "合成数据",
        "设计预检": good,
        "拦截": rejected,
        "频率边界检查": True,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
