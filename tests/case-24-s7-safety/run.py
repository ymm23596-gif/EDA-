"""仅回放合成数据。项目接口测试用临时目录，不改仓库 state.json。"""
import json
import sys
from pathlib import Path
from copy import deepcopy
from tempfile import TemporaryDirectory
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
import s7
from m11 import lineage
from m17_sources import safety


def fixture():
    state = dict(requirements_baseline={"REQ-01": {"networked": True}}, rigor_level="L2",
                 schematic={"handoff": {"networks": {"V": {"kind": "power"}}}})
    base = dict(data_kind="fixture", baseline=s7.digest(state["requirements_baseline"]),
                level="L2", version="SIM-24")
    product = dict(base, scope=dict(networked=True, programmable=True, processes_data=False),
                   enabled=True, decision_ref="模拟选择", plaintext_keys=False,
                   controls={k: dict(reviewed=True, ref="模拟编号") for k in s7.CONTROLS},
                   guides={k: dict(applicable=False, edition="模拟版本", ref="模拟编号", reason="合成案例")
                           for k in s7.GUIDES})
    bench = dict(base, sample="SIM-A", domain="低压", record="SIM-LOG", design=lineage(state),
                 unpowered=True, unpowered_time=0, limits_ref="模拟限值", rails={"V": dict(ohm=10, minimum_ohm=8)},
                 interlock_verified=True, interlock_ref="模拟联锁", stages=[])
    for i, name in enumerate(("power", "system"), 1):
        bench["stages"].append(dict(name=name, time=i, monitored=True, current_limited=True, log_ref="模拟",
                                   limits=dict(max_current_a=1, max_voltage_v=2, max_temperature_c=30),
                                   readings=[dict(current_a=0.1, voltage_v=1, temperature_c=20, trip=False)]))
    return state, product, bench


def main():
    state, product, bench = fixture()
    blocked = []

    def reject(reason, fn, *args):
        try:
            fn(*args)
        except ValueError as exc:
            assert reason in str(exc), (reason, exc)
            blocked.append(str(exc))
        else:
            raise AssertionError(reason)

    assert s7.policy(dict(state, requirements_baseline={}))["mode"] == "未触发"
    assert len(s7.status(state)["options"]) == 5
    for flag in s7.FLAGS:
        assert s7.triggers(dict(state, requirements_baseline=[{flag: True}])) == [flag]
    assert "programmable" in s7.triggers(state, {"bsp": {"test": 1}})
    assert s7.release(dict(state, rigor_level="L1"), "SIM-24")["mode"] == "提示"
    reject("尚未确认", s7.release, state, "SIM-24")
    assert s7.product(state, dict(product, enabled=False))["mode"] == "已确认不启用"
    reject("等待用户", s7.product, state, dict(product, decision_ref=""))
    high = dict(state, rigor_level="L3")
    reject("强制", s7.product, high, dict(product, level="L3", enabled=False))
    assert s7.product(high, dict(product, level="L3"))["mode"].startswith("评审记录")
    reject("明文", s7.product, state, dict(product, plaintext_keys=True))
    reject("禁止提供", s7.product, state, dict(product, secret=None))
    reject("已触发", s7.product, state, dict(product, scope=dict(product["scope"], networked=False)))
    for k in s7.CONTROLS:
        row = deepcopy(product)
        row["controls"][k]["reviewed"] = False
        reject(k, s7.product, state, row)
    for k in s7.GUIDES:
        row = deepcopy(product)
        row["guides"][k]["edition"] = ""
        reject(k, s7.product, state, row)
    assert s7.bench(state, bench)["complete"]
    reject("改版", s7.bench, dict(state, routing={"rev": 2}), bench)
    reject("低压", s7.bench, dict(state, high_voltage=True), bench)
    reject("断电", s7.bench, state, dict(bench, unpowered=False))
    reject("阻抗", s7.bench, state, dict(bench, rails={"V": dict(ohm=1, minimum_ohm=8)}))
    reject("联锁", s7.bench, state, dict(bench, interlock_verified=False))
    reject("顺序", s7.bench, state, dict(bench, stages=bench["stages"][::-1]))
    reject("未完成", s7.bench, state, dict(bench, stages=bench["stages"][:1]))
    for k in ("monitored", "current_limited"):
        row = deepcopy(bench)
        row["stages"][0][k] = False
        reject("限流", s7.bench, state, row)
    hv = dict(bench, domain="市电", remote_only=False, special_record="模拟专项编号",
              insulated_tools=True, single_hand_review=True, discharge_procedure=True,
              qualified_onsite=True, supervisor=True, special_passed=True)
    del hv["stages"]
    assert s7.bench(state, hv)["special_passed"]
    for k in ("remote_only", "supervisor", "qualified_onsite", "discharge_procedure"):
        reject("现场", s7.bench, state, dict(hv, **{k: not hv[k]}))
    stops = []
    for key in [*s7.LIMITS, "trip"]:
        row = deepcopy(bench)
        row["stages"][1]["readings"][0][key] = True if key == "trip" else 100
        gate = s7.bench(state, row)
        assert gate["stop"] and not gate["complete"] and not gate["offline_only"]
        stops.append(gate["reason"][0])
    # 在临时目录模拟工程入口，强制隔离真实状态文件。
    with TemporaryDirectory(dir=s7.ROOT / "projects") as tmp, patch.object(s7, "BASE", Path(tmp)):
        path = Path(tmp)/"review.json"
        def write(path, data):
            path.write_text(json.dumps(data), encoding="utf8")
        write(path, product)
        reject("真实工程", s7.register, state, path, True)
        write(path, dict(product, data_kind="project"))
        updated, result = s7.register(state, path, True)
        assert s7.status(updated) == result
        assert "controls" not in json.dumps(s7.release(updated, bench["version"]))
        reject("版本", s7.release, updated, "SIM-other")
        stage = Path(tmp)/"bench.json"
        live = dict(bench, design=lineage(updated), data_kind="project")
        write(stage, live)
        ok, proof = s7.register(updated, stage, False)
        assert safety(ok, live, "project") == proof
        reject("同版", s7.verify_sample, ok, "other", live["version"])
        live["stages"][1]["readings"][0]["trip"] = True
        write(stage, live)
        reject("已变化", s7.verify_sample, ok, live["sample"], live["version"])
        failed, _ = s7.register(updated, stage, False)
        reject("等待同版", safety, failed, live, "project")
        live["fault"] = dict(cutoff=True, cutoff_ref="模拟", symptom="模拟", conditions="模拟", measurements_ref="模拟")
        write(stage, live)
        offline, proof = s7.register(updated, stage, False)
        assert safety(offline, live, "project")["offline_only"] and not proof["complete"]
        reject("等待同版", s7.verify_sample, offline, live["sample"], live["version"])
        write(path, {})
        reject("已变化", s7.release, updated, bench["version"])
    return dict(data_kind="fixture", rejected=blocked, software_stops=stops,
                physical_cutoff="未执行", security="仅核对记录", offline="仅允许 M17 复核既有资料")


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2))
