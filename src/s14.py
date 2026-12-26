"""S14 多工况直流复核与故障演练。"""

import argparse
import json
import subprocess
from copy import deepcopy

import dc_sim
import m15_spice
import task_mode
from m02 import ROOT, read_json
from m10 import digest
from s14_spice import cross_check

CASE = ROOT / "tests/case-61-s14-scenarios"
FAILURES = (ValueError, OSError, subprocess.SubprocessError, ArithmeticError)
FIELDS = {
    "analysis",
    "data_kind",
    "fingerprint",
    "fixed_v",
    "resistors",
    "limits_v",
    "scenarios",
    "open_load_basis",
    "cross_check",
}


def variants(plan):
    if (
        plan["analysis"] != "s14"
        or set(plan) - FIELDS
        or type(plan.get("cross_check", False)) is not bool
    ):
        raise ValueError("S14 输入项不符")
    scenarios = plan["scenarios"]
    if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= 32:
        raise ValueError("请提供 1 至 32 个命名工况")
    for ref, spec in plan["resistors"].items():
        if not isinstance(spec, dict) or set(spec) - {"ohm", "tol", "max_mw"}:
            raise ValueError(ref + " 电阻字段无效")
    names = {"标称"}
    base = {k: v for k, v in plan.items() if k not in ("scenarios", "cross_check")}
    base["analysis"] = "dc"
    yield "标称", "normal", base, [], {}
    for change in scenarios:
        if not isinstance(change, dict) or set(change) - {
            "name",
            "kind",
            "fixed_v",
            "ohm",
            "open",
        }:
            raise ValueError("工况仅可覆盖电压、阻值或断开指定电阻")
        name = change.get("name")
        kind = change.get("kind")
        if (
            not isinstance(name, str)
            or not name.strip()
            or name.strip().casefold() in names
            or not name.strip().isprintable()
            or len(name) > 64
        ):
            raise ValueError("工况名为空、过长或重复")
        name = name.strip()
        names.add(name.casefold())
        if kind not in ("normal", "fault"):
            raise ValueError("请明确 normal 或 fault")
        voltages = change.get("fixed_v", {})
        resistors = change.get("ohm", {})
        opened = change.get("open", [])
        if (
            not isinstance(voltages, dict)
            or not isinstance(resistors, dict)
            or not isinstance(opened, list)
            or not all(isinstance(k, str) for k in opened)
            or len(set(opened)) != len(opened)
            or set(voltages) - set(base["fixed_v"])
            or (set(resistors) | set(opened)) - set(base["resistors"])
            or set(resistors) & set(opened)
            or (opened and kind != "fault")
            or not (voltages or resistors or opened)
        ):
            raise ValueError(name + " 存在未知位号、电压源、空变更或开路冲突")
        updated = deepcopy(base)
        updated["fixed_v"].update(voltages)
        for ref, ohm in resistors.items():
            updated["resistors"][ref]["ohm"] = ohm
        yield (
            name,
            kind,
            updated,
            opened,
            {k: v for k, v in change.items() if k not in ("kind", "name")},
        )


def evaluate(state, plan):
    epoch = task_mode.ticket()
    scenarios = list(variants(plan))
    pins = state["schematic"]["handoff"]["pin_nets"]
    rows = []
    issues = []
    observations = []
    missing = []
    tool = None
    runs = 0
    if plan.get("cross_check"):
        try:
            tool = m15_spice.discover()
        except FAILURES:
            tool = None
        if not tool:
            missing.append("未找到可用的 ngspice，工作点未交叉复核")

    def check():
        task_mode.check(epoch)

    for name, kind, model, opened, change in scenarios:
        check()
        row = {"name": name, "kind": kind, "change": change}
        try:
            result = dc_sim.solve(state, model, opened=opened, checkpoint=check)
        except dc_sim.FloatingNodes as exc:
            if kind != "fault":
                raise
            row.update(status="浮空", issues=[str(exc)], cases=0)
        else:
            row.update(result)
            if tool:
                check()
                try:
                    proof = cross_check(tool, pins, model, opened, result["nominal_v"])
                    runs += 1
                    row["spice"] = proof
                    if proof["mismatches"]:
                        missing.append(
                            name + " 工作点结果不一致 " + str(proof["mismatches"])
                        )
                except FAILURES as exc:
                    missing.append(name + " 工作点未完成 " + str(exc))
        bucket = issues if kind == "normal" else observations
        bucket.extend(f"{name} · {issue}" for issue in row["issues"])
        rows.append(row)
    check()
    return {
        "analysis": "s14",
        "plan_id": digest(plan),
        "fingerprint": plan["fingerprint"],
        "data_kind": plan["data_kind"],
        "status": "发现问题"
        if issues
        else "覆盖不足"
        if missing
        else "故障影响待复核"
        if observations
        else "所列直流工况通过",
        "evidence": "节点电压法解析估算"
        + ("，" + tool[1] + " 仅复核各工况标称阻值工作点" if runs else ""),
        "issues": issues,
        "fault_observations": observations,
        "incomplete": missing,
        "scenarios": rows,
        "cases": sum(r["cases"] for r in rows),
        "spice_runs": runs,
        "limits_v": plan["limits_v"],
        "fixed_v": plan["fixed_v"],
        "resistors": plan["resistors"],
        "connections": {ref: pins[ref] for ref in plan["resistors"]},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--example", action="store_true", help="仅执行内置合成案例")
    parser.add_argument(
        "--spice", action="store_true", help="对合成案例进行 ngspice 工作点交叉复核"
    )
    parser.add_argument("--html", action="store_true", help="生成单文件离线报告")
    args = parser.parse_args()
    if not args.example:
        parser.error("工程任务使用 src/postflight.py --simulate yes --power 工况文件")
    s = read_json(CASE / "upstream.json")
    plan = read_json(CASE / "scenarios.json")
    if plan["data_kind"] != "fixture" or s["schematic"]["data_kind"] != "fixture":
        raise ValueError("只允许合成案例")
    if args.spice:
        plan["cross_check"] = True
    result = evaluate(s, plan)
    if args.html:
        from s14_report import export

        result["html"] = export(result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 3 if result["issues"] or result["incomplete"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
