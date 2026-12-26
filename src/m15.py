"""M15 电源审查与降阶仿真。"""

import argparse
import sys
from copy import deepcopy
from pathlib import Path

from m02 import ROOT, read_json
from m10 import digest
from m12_archive import replace_json
from m13_runtime import LOCAL, writer
from m15_power import pos, require, sweep, tree
from m15_spice import discover

CASE = ROOT / "tests/case-15-m15-power"


def assess(state, plan, tool=None):
    sch = state["schematic"]
    h = sch["handoff"]
    level = h["rigor_level"]
    require(level == state["rigor_level"], "级别不匹配")
    if sch["data_kind"] == "project":
        require(
            state["selection"]["confirmed_id"] == h["proposal_id"], "选型版本不匹配"
        )
    rails = tree(sch, state["manual_review"], plan)
    issues = []
    margins = {}
    records = {}
    constraints = []
    missing = []
    for rail, a in rails:
        ref = a["ref"]
        print("M15", ref, rail, file=sys.stderr, flush=True)
        current = a["max_a"]
        ripple = (
            a["voltage"]
            * (1 - a["voltage"] / a["input_v"])
            / (pos(a["l_min_uh"]) * 1e-6 * pos(a["fs_min_hz"]))
        )
        peak = current + ripple / 2
        require(ripple>=0 and peak>0,rail+" 降压拓扑输入输出或峰值电流不符")
        ratio = pos(a["isat_a"]) / peak
        row = margins[rail] = {"ref": ref, "peak_a": peak, "isat_ratio": ratio, "ripple_pp_a":ripple, "valley_a":current-ripple/2, "isat_margin_a":a["isat_a"]-1.3*peak}
        if ratio < 1.3:
            issues.append(rail + " " + a["inductor"] + " 饱和电流不足")
        if level == "L1":
            continue
        losses = a["loss_w"]
        require(
            set(losses) >= {"switch", "conduction"} and a["thermal_path"].strip(),
            "缺热路径或损耗分解",
        )
        loss = max(
            sum(pos(v) for v in losses.values()),
            current * a["voltage"] * (1 / a["efficiency"] - 1),
        )
        tj = pos(a["ambient_k"]) - 273.15 + pos(a["theta_c_w"]) * loss
        row.update(loss_w=loss, tj_c=tj, headroom_c=pos(a["tj_max_c"]) - tj)
        if row["headroom_c"] <= 0:
            issues.append(rail + " " + ref + " 结温越限")
        if pos(a["limit_a"]) < peak or a["limit_a"] > pos(a["short_max_a"]):
            issues.append(rail + " " + ref + " 限流值越界")
        if a.get("model") != "incremental-rc-v1":
            missing.append(ref)
        trials = records[rail] = []
        for option in a["options"]:
            run = sweep(a, option, tool)
            trials.append(run)
            if not run["failures"]:
                break
        require(trials, rail + " 无可复核方案")
        last = trials[-1]
        row.update(
            phase_deg=last["min_phase_deg"],
            drop_mv=last["worst_drop_mv"],
            recovery_us=last["worst_recovery_us"],
            improvement_mv=trials[0]["worst_drop_mv"] - last["worst_drop_mv"],
        )
        issues.extend(rail + " " + ref + " " + reason for reason in last["failures"])
        if type(a["fitted"]) is not int or a["fitted"] != len(trials) - 1:
            issues.append(rail + " 候选方案尚未回填 M04，须变更后重新核对")
        for cap in last["option"]["caps"]:
            pins = h["pin_nets"].get(cap["ref"], {})
            if (
                len(pins) != 2
                or rail not in pins.values()
                or not any(
                    h["networks"].get(n, {}).get("kind") == "ground"
                    for n in pins.values()
                )
            ):
                issues.append(rail + " " + cap["ref"] + " 电容连接未核实")
            target = cap["near"]
            require(
                target != cap["ref"] and rail in h["pin_nets"][target].values(),
                "去耦位置不在目标网络",
            )
            constraints.append(
                {
                    "ref": cap["ref"],
                    "near": target,
                    "max_mm": pos(cap["max_mm"]),
                    "rail": rail,
                }
            )
    return {
        "data_kind": sch["data_kind"],
        "fingerprint": sch["fingerprint"],
        "rigor_level": level,
        "input_id": digest(plan),
        "review_ready": not issues,
        "issues": issues,
        "margins": margins,
        "rails": dict(rails),
        "records": records,
        "missing_models": missing,
        "handoff": {"M06": constraints} if not issues else None,
    }


def render(result):
    lines = [
        "# 电源与仿真验证报告",
        "",
        result["data_kind"]
        + " · "
        + result["rigor_level"]
        + " · "
        + ("通过所列检查" if result["review_ready"] else "禁止进入 PCB"),
        "",
        "## 电源树与时序",
        "",
        "| 输入 → 变换 → 输出 | EN → PGOOD | 就绪 ms | 负载 | 阶跃 A |",
        "|---|---|---:|---|---:|",
    ]
    for rail, a in result["rails"].items():
        sites = "、".join(x["site"] for x in a["loads"])
        lines.append(
            f"| {a['vin_net']} → {a['ref']} → {rail} | {a['en_net']} → {a['pg_net']} | {a.get('ready_ms', '跳过')} | {sites} | {a['step_a']:.3f} |"
        )
    lines += [
        "",
        "## 最坏裕量",
        "",
        "| 网络 | 峰值 A | 饱和比 | 结温余量 ℃ | 相位裕量 ° | 跌落改善 mV |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for rail, m in result["margins"].items():
        lines.append(
            "| "
            + rail
            + " | "
            + " | ".join(
                f"{m[k]:.3f}" if k in m else "跳过"
                for k in (
                    "peak_a",
                    "isat_ratio",
                    "headroom_c",
                    "phase_deg",
                    "improvement_mv",
                )
            )
            + " |"
        )
    lines += [
        "",
        "## 去耦复验",
        "",
        "| 网络 | 轮次 | 电容 | 最坏跌落 mV | 最坏恢复 µs | 证据 | 越限项 |",
        "|---|---:|---|---:|---:|---|---|",
    ]
    for rail, trials in result["records"].items():
        for i, t in enumerate(trials):
            caps = "、".join(
                c["ref"] + " " + str(c["effective_uf"]) + " µF"
                for c in t["option"]["caps"]
            )
            lines.append(
                f"| {rail} | {i + 1} | {caps} | {t['worst_drop_mv']:.3f} | {t['worst_recovery_us']:.3f} | {t['evidence']} | {'、'.join(t['failures']) or '无'} |"
            )
    if result["records"]:
        lines += ["", "## 越限定位与复验依据", ""]
        for rail, trials in result["records"].items():
            for i, t in enumerate(trials):
                for issue, indices in t["failures"].items():
                    basis = {
                        "负载阶跃跌落": "drop_mv",
                        "环路相位裕量": "phase_deg",
                        "恢复时间": "recovery_us",
                        "短路限流": "short_a",
                        "启动或短路恢复": "startup_v",
                    }[issue]
                    pick = min if basis == "phase_deg" else max
                    index = pick(indices, key=lambda k: t["rows"][k][basis])
                    point = t["rows"][index]
                    lines.append(
                        f"- {rail} / {result['rails'][rail]['ref']} 第 {i + 1} 轮，{issue}，工况 {index} 的 {basis} 为 {point[basis]:.4f}。"
                    )
                if i and t["option"]["loop"] == trials[i - 1]["option"]["loop"]:
                    lines.append(
                        f"- {rail} 第 {i + 1} 轮保持环路模型，调整输出去耦后最坏跌落变化 {t['worst_drop_mv'] - trials[i - 1]['worst_drop_mv']:+.3f} mV。归因仅限该模型。"
                    )
    lines += [
        "",
        "## 证据范围",
        "",
        "饱和与结温为解析估算。相位目标 50～60°，下限 45°。时序依据输入声明。仅对标有工具版本的降阶模型执行瞬态和交流仿真，不能证明实物性能。解析估算未验证启动和短路波形。",
        "",
        "缺少可运行模型的电源级为 "
        + ("、".join(result["missing_models"]) or "无或已裁剪")
        + "。本模块未使用厂商晶体管级模型。",
        "",
    ]
    lines.extend("- " + i for i in result["issues"])
    return "\n".join(lines).rstrip() + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("plan", type=Path, nargs="?")
    p.add_argument("--example", action="store_true")
    args = p.parse_args()
    require(args.example != bool(args.plan), "指定 --example 或工程输入文件")
    path = CASE / "upstream.json" if args.example else ROOT / ".eda-master/state.json"
    state = read_json(path)
    file = (CASE / "power.json" if args.example else args.plan).resolve()
    require(file.is_relative_to(ROOT), "输入须位于工程目录")
    sch = state["schematic"]
    require(
        sch["data_kind"] == ("fixture" if args.example else "project"),
        "工程与案例须隔离",
    )
    if not args.example:
        require(
            sch["review_ready"] and sch["handoff"]["next_module"] in ("M05", "M15"),
            "等待 M04",
        )
        from workflow import describe, invalidate_after, persist
        original = deepcopy(state)
        invalidate_after(state,4)
        sch["handoff"]["next_module"] = "M15"
        state["power_review"] = {
            "review_ready": False,
            "fingerprint": sch["fingerprint"],
        }
        describe(state,"M15",state["power_review"],False,"M15")
        persist(ROOT,original,state)
    plan = read_json(file)
    result = assess(state, plan, None if state["rigor_level"] == "L1" else discover())
    out = (
        CASE / "实际输出" if args.example else LOCAL.parent / "m15" / result["input_id"]
    )
    out.mkdir(parents=True, exist_ok=True)
    report = out / "电源与仿真验证报告.md"
    record = out / "simulation.json"
    report.write_text(render(result), encoding="utf8", newline="\n")
    replace_json(record, result)
    summary = {k: v for k, v in result.items() if k not in ("rails", "records")}
    summary.update(
        report=report.relative_to(ROOT).as_posix(),
        simulation=record.relative_to(ROOT).as_posix(),
    )
    if args.example:
        replace_json(out / "state.json", {"power_review": summary})
    else:
        replace_json(out / "input.json", plan)
        updated = dict(state,power_review=summary)
        describe(updated,"M15",summary,summary["review_ready"],"M05")
        persist(ROOT,state,updated)
    print(summary["report"], summary["issues"])
    return 0 if result["review_ready"] else 2


if __name__ == "__main__":
    LOCAL.mkdir(parents=True, exist_ok=True)
    with writer(LOCAL):
        sys.exit(main())
