"""K26 只读复核外部台架记录和产品安全评审。无电源或烧录器控制接口。"""
import interactions as qa
import argparse
import json
import math
from pathlib import Path

from m02 import ROOT, read_json
from m10 import digest, file_digest

BASE = ROOT / "projects/s7-local"
FLAGS = ("networked", "programmable", "processes_data")
CONTROLS = ("secure_boot", "signature", "key_storage", "encrypted_transport",
            "debug_lock", "controlled_provisioning", "injection_audit")
GUIDES = ("IEC62443", "NIST-IoT", "PSA", "SESIP")
LIMITS = {"current_a": "max_current_a", "voltage_v": "max_voltage_v", "temperature_c": "max_temperature_c"}
NOTICE = "仅审核已有记录，不能控制电源或确认物理断电。高压须由合格人员依现场专项程序处理。"


def require(ok, reason):
    if not ok:
        raise ValueError("S7 " + reason)


def text(v):
    return isinstance(v, str) and bool(v.strip())


def numeric(x):
    require(type(x) in (float, int) and math.isfinite(x), "读数或阈值无效")
    return x


def triggers(state, contract=None):
    active = set()

    def visit(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in FLAGS and v is True:
                    active.add(k)
                visit(v)
        elif isinstance(x, list):
            for v in x:
                visit(v)

    visit(state.get("requirements_baseline"))
    visit(state.get("product_scope"))
    sch = (state.get("schematic") or {}).get("handoff") or {}
    # 新交接显式标出可编程器件，旧档缺字段时沿用保守判定。
    if sch.get("programmable", bool(sch.get("part_codes"))) or (contract or {}).get("bsp"):
        active.add("programmable")
    return sorted(active)


def policy(state, contract=None):
    level = state["rigor_level"]
    require(level in ("L1", "L2", "L3"), "未知级别")
    reasons = triggers(state, contract)
    mode = {"L1": "提示", "L2": "待确认", "L3": "强制"}[level] if reasons else "未触发"
    return {"reasons": reasons, "mode": mode}


def identity(state, row):
    require(state.get("requirements_baseline") and row["baseline"] == digest(state["requirements_baseline"])
            and row["level"] == state["rigor_level"] and text(row["version"]), "基线、级别或版本不符")


def product(state, row, contract=None):
    identity(state, row)
    require(set(row) <= {"data_kind", "baseline", "level", "version", "scope", "enabled", "decision_ref",
                         "guides", "controls", "plaintext_keys"}, "只接受评审字段，禁止提供密钥")
    scope = row["scope"]
    require(set(scope) == set(FLAGS) and all(type(v) is bool for v in scope.values()), "产品范围不完整")
    require(set(triggers(state, contract)) <= {k for k in FLAGS if scope[k]}, "不得排除已触发的产品范围")
    status = policy(dict(state, product_scope=scope), contract)
    if not status["reasons"]:
        return status
    enabled = qa.resolve(row.get("enabled"), True, "按适用范围启用产品安全核对")
    require(enabled is None or type(enabled) is bool, "启用决策须为布尔值")
    if row["level"] == "L2":
        require(type(enabled) is bool and text(row.get("decision_ref")), "L2 等待用户确认是否启用")
    if row["level"] == "L3":
        require(enabled is True, "L3 产品安全强制启用")
    if enabled is not True:
        return dict(status, mode="已确认不启用" if row["level"] == "L2" else "提示")
    require(row.get("plaintext_keys") is False, "密钥禁止明文存储")
    controls = row.get("controls", {})
    require(set(controls) == set(CONTROLS), "安全控制项不全")
    for key, item in controls.items():
        require(set(item) == {"reviewed", "ref"} and item["reviewed"] is True and text(item["ref"]),
                key + " 缺复核记录")
    guides = row.get("guides", {})
    require(set(guides) == set(GUIDES), "指南适用性未逐项核对")
    for key, item in guides.items():
        require(set(item) == {"applicable", "edition", "ref", "reason"}
                and type(item["applicable"]) is bool
                and all(text(item[k]) for k in ("edition", "ref", "reason")), key+" 缺受控版本或依据")
    return dict(status, mode="评审记录齐备，适用性待核验")


def local_file(path):
    path = path.resolve(strict=True)
    require(path.is_relative_to(BASE.resolve()) and path.is_relative_to(ROOT)
            and path.is_file() and path.suffix == ".json", "记录须位于 projects/s7-local")
    return path


def receipt(path):
    return {"file": path.relative_to(ROOT / "projects").as_posix(), "sha256": file_digest(path)}


def load(ref):
    path = local_file(ROOT / "projects" / ref["file"])
    require(receipt(path) == ref, "记录已变化，须重新登记")
    return read_json(path)


def release(state, version, contract=None):
    require(not state.get("s7_product_blocked"), "产品评审登记失败，须重新复核")
    ref = state.get("s7_product")
    if not ref:
        result = policy(state, contract)
        require(result["mode"] not in ("待确认", "强制"), "产品安全尚未确认或登记")
        return result if result["reasons"] else None
    row = load(ref)
    require(row["version"] == version, "产品评审版本不符")
    return dict(product(state, row, contract), sha256=ref["sha256"])


def status(state):
    try:
        if state.get("s7_product_blocked"):
            return {"mode": "待重新复核"}
        if state.get("s7_product"):
            return product(state, load(state["s7_product"]))
        result = policy(state)
        if result["mode"] == "待确认":
            result.update(question="是否启用本项目的 K26 产品安全检查？",
                          options=["A 启用 ⭐ 覆盖固件与数据风险", "B 本项目不启用",
                                   "C 待补齐范围再决定", qa.OPTION, "D 其它____"])
        return result
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        return {"mode": "待重新复核"}


def bench(state, row):
    from m11 import lineage
    from s1 import triggers as safety_triggers
    identity(state, row)
    require(row["design"] == lineage(state), "工程已改版")
    domain = row["domain"]
    require(domain in ("低压", "高压", "市电") and text(row["sample"]) and text(row["record"]),
            "样机编号、记录或电压类别缺失")
    flags = safety_triggers(state)
    require(domain != "低压" or not {"mains", "high_voltage"}.intersection(flags), "禁止降为低压")
    gate = {k: row[k] for k in ("version", "sample", "domain", "record", "design")}
    gate.update(complete=False, data_kind="project")
    if domain != "低压":
        require(all(row.get(k) is True for k in ("qualified_onsite", "supervisor", "insulated_tools",
                "single_hand_review", "discharge_procedure", "special_passed"))
                and row.get("remote_only") is False and text(row.get("special_record"))
                and "stages" not in row,
                "等待现场专项安全程序，禁止仅凭远程指导")
        return dict(gate, complete=True, special_passed=True, special_record=row["special_record"])
    require(row.get("unpowered") is True and text(row.get("limits_ref")), "缺断电阻抗记录或受控限值依据")
    rails = row["rails"]
    nets = state["schematic"]["handoff"]["networks"]
    require(rails and set(rails) == {n for n,s in nets.items() if s.get("kind") in ("power","adc_supply")},
            "逐电源网阻抗记录不齐")
    for rail in rails.values():
        require(numeric(rail["ohm"]) >= numeric(rail["minimum_ohm"]) > 0, "阻抗不满足项目下限")
    require(row.get("interlock_verified") is True and text(row.get("interlock_ref")),
            "缺外部自动停机联锁验证")
    prior = numeric(row["unpowered_time"])
    stages = row["stages"]
    for i, stage in enumerate(stages):
        require(i < 2 and stage["name"] == ("power", "system")[i] and numeric(stage["time"]) > prior,
                "阶段顺序或时间错误")
        prior = stage["time"]
        require(stage.get("monitored") is True and stage.get("current_limited") is True
                and text(stage.get("log_ref")), "缺限流或首上电监测")
        limits = stage["limits"]
        require(all(numeric(limits[k]) > 0 for k in LIMITS.values()), "限值无效")
        require(stage["readings"], "缺监测读数")
        for reading in stage["readings"]:
            require(type(reading["trip"]) is bool, "缺联锁状态")
            exceeded = [k for k, upper in LIMITS.items() if numeric(reading[k]) > limits[upper]]
            require(reading["current_a"] >= 0 and reading["voltage_v"] >= 0, "请填电流与电压幅值")
            if exceeded or reading["trip"]:
                fault = row.get("fault", {})
                cutoff = fault.get("cutoff") is True and text(fault.get("cutoff_ref"))
                documented = all(text(fault.get(k)) for k in ("symptom", "conditions", "measurements_ref"))
                return dict(gate, stop=True, reason=exceeded or ["external_trip"],
                            stage=stage["name"], cutoff_recorded=cutoff, incident_recorded=documented,
                            offline_only=cutoff and documented and i == len(stages)-1
                            and reading is stage["readings"][-1])
    require(len(stages) == 2, "分阶段记录未完成")
    return dict(gate, complete=True)


def verify_sample(state, sample, version, *, offline=False):
    gate = state.get("module_results", {}).get("S7", {})
    require((gate.get("complete") is True or (offline and gate.get("offline_only") is True))
            and gate.get("sample") == sample
            and gate.get("version") == version, "等待同版样机安全记录")
    row = load(gate["evidence"])
    require({**bench(state, row), "evidence": gate["evidence"]} == gate, "安全记录与登记不符")
    return gate


def register(state, path, is_product):
    ref = receipt(local_file(path))
    row = load(ref)
    require(row.get("data_kind") == "project", "仅登记真实工程记录")
    if is_product:
        result = product(state, row)
        updated = dict(state, product_scope=row["scope"], s7_product=ref)
        updated.pop("s7_product_blocked", None)
        return updated, result
    gate = dict(bench(state, row), evidence=ref)
    return dict(state, module_results={**state.get("module_results", {}), "S7": gate}), gate


def main():
    from m11 import STATE, lineage, save_state
    from m13_runtime import LOCAL, writer
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--product", type=Path)
    group.add_argument("--bench", type=Path)
    args = parser.parse_args()
    print(NOTICE)
    if not (args.product or args.bench):
        state = read_json(STATE)
        print(json.dumps(dict(status(state), baseline=digest(state["requirements_baseline"]),
                              design=lineage(state)), ensure_ascii=False))
        return
    LOCAL.mkdir(parents=True, exist_ok=True)
    with writer(LOCAL):
        state = read_json(STATE)
        require(state.get("requirements_baseline"), "等待实际项目需求基线")
        try:
            updated, result = register(state, args.product or args.bench, bool(args.product))
        except (ValueError, TypeError, KeyError, OSError, AttributeError):
            if args.product:
                save_state(state, dict(state, s7_product_blocked=True))
            if args.bench and state.get("module_results", {}).get("S7"):
                blocked = dict(state["module_results"], S7={"complete": False, "status": "待重新复核"})
                save_state(state, dict(state, module_results=blocked))
            raise
        save_state(state, updated)
        print(json.dumps(result, ensure_ascii=False))
        if result.get("stop"):
            raise SystemExit("S7 异常，流程已阻断。须由现场人员核实停机与故障记录。")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
        raise SystemExit("S7 暂停 " + str(exc)) from exc
