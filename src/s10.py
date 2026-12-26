"""S10 跨手册审查。输入为已核读的参数与曲线摘录，输出为解析估算。"""
import argparse
import json
from pathlib import Path

from m02 import ROOT, read_json
from m10 import digest, file_digest
from s10_checks import flag, label, num, single, timing

KINDS = {"on", "off", "io", "i2c", "spi", "can", "irq", "bias", "soa", "thermal"}
LEVELS = ("缺陷", "风险", "缺失")
BAD = (ValueError, KeyError, TypeError, AttributeError, ArithmeticError, IndexError)


def required(state):
    return (state["rigor_level"] in ("L2", "L3") or "S10" in state.get("active_special_packs", [])
            or bool(((state.get("schematic") or {}).get("handoff") or {}).get("S13")))


def binding(state, review):
    return digest([state.get("requirements_baseline"), state["rigor_level"],
                   state.get("manual_review"), state.get("schematic"), state.get("power_review"),
                   review.get("pcb_uuid"), review.get("finish_digest"),
                   review.get("checks"),review.get("erc"),review.get("rounds"),review.get("drc_count"),
                   (review.get("handoff") or {}).get("M11"),
                   file_digest(Path(__file__)), file_digest(Path(__file__).with_name("s10_checks.py"))])


def assess(state, record):
    findings, checks, schedules = [], [], {}
    locations = {}
    excluded = {}
    kind = state.get("schematic", {}).get("data_kind")
    pins = {}
    manuals = {}
    codes = {}
    covered = set()
    used = set()
    edges = []

    def issue(i, severity, symptom, fix):
        location, evidence = locations.get(i, (str(i), "缺少受控手册依据"))
        findings.append(dict(severity=severity, location=location, symptom=symptom,
                             evidence=evidence, patch=fix))

    try:
        sch = state["schematic"]
        manual = state["manual_review"]
        if (kind not in ("project", "fixture") or manual["data_kind"] != kind
                or sch["review_ready"] is not True or manual["review_ready"] is not True
                or not state.get("requirements_baseline")):
            raise ValueError("需同类已放行的 M03、M04 与需求基线")
        handoff = sch["handoff"]
        if kind == "project" and label(manual["proposal_id"]) != handoff["proposal_id"]:
            raise ValueError("M03 手册与 M04 原理图对应不同选型版本")
        codes = handoff["part_codes"]
        pins = {ref+"."+pin: net for ref, table in handoff["pin_nets"].items()
                for pin, net in table.items() if net}
        if not pins or set(codes) != set(handoff["pin_nets"]):
            raise ValueError("缺少逐脚网表或位号料号映射")
        manuals = {m["code"]: m for m in manual["datasheets_read"]}
        if set(manual.get("required", [])) - set(manuals):
            raise ValueError("M03 必读手册记录不全")
        if (record["data_kind"] != kind or label(record["fingerprint"]) != sch["fingerprint"]):
            raise ValueError("审查记录与 M04 指纹或数据类别不符")
        rows = record["rows"]
        if not isinstance(rows, list) or not rows:
            raise ValueError("未提供审查行")
        excluded = record.get("not_applicable", {})
        if not isinstance(excluded, dict) or set(excluded) - KINDS:
            raise ValueError("不适用范围无效")
        omitted = record.get("excluded_pins", {})
        if not isinstance(omitted, dict) or set(omitted) - set(pins):
            raise ValueError("豁免引脚未对应 M04")
        for key, why in omitted.items():
            label(why)
            covered.add(key)
    except BAD as exc:
        issue("全板", "缺失", f"审查输入不完整或失效，{exc}", "补齐 M03、M04 与同版 s10 参数表，核对页码和曲线")
        rows = []
        excluded = {}

    for i, row in enumerate(rows, 1):
        locations[i] = (f"第 {i} 项", "待补手册页码及图表名")
        try:
            rule = label(row["kind"])
            net = label(row["net"])
            points = row["pins"]
            if not isinstance(points, list) or not points or not all(isinstance(p, str) for p in points):
                raise ValueError("须列出相关引脚")
            where = f"{rule} · {net} · " + " / ".join(points)
            locations[i] = (where, "待补手册页码及图表名")
            if any(pins.get(p) != net or p in omitted for p in points):
                raise ValueError("引脚与 M04 网络不符或重复豁免")
            if rule in ("io", "i2c", "spi", "can", "irq") and len({p.split(".")[0] for p in points}) < 2:
                raise ValueError("跨器件核对须提供通信两端")
            refs = {p.split(".")[0] for p in points}
            sources = []
            for ref in sorted(refs):
                doc = row["sources"][ref]
                page = doc["page"]
                rev, title, section = (label(doc[k]) for k in ("revision", "document", "section"))
                if type(page) is not int or page < 1:
                    raise ValueError(f"{ref} 页码无效")
                part = codes[ref]
                if doc["code"] != part:
                    raise ValueError(f"{ref} 手册料号与 M04 不符")
                if part in manuals and (rev != manuals[part]["revision"] or title != manuals[part]["ref"]):
                    raise ValueError(f"{ref} 手册或版本与 M03 不符")
                sources.append(f"{ref} {title} {rev} p.{page} {section}")
            locations[i] = (where, " / ".join(sources))
            covered.update(points)
            used.add(rule)
            if rule in ("on", "off"):
                lower = num(row["min_ms"], signed=True)
                upper = num(row["max_ms"], signed=True)
                if lower > upper:
                    raise ValueError("时序最小值超过最大值")
                flag(row["requires_good"])
                a, b = label(row["from"]), label(row["to"])
                if any(not any(rail in handoff["pin_nets"][ref].values() for ref in refs)
                       for rail in (a, b)):
                    raise ValueError("依赖两端器件与 M04 电源轨不符")
                edges.append((i, dict(row, phase=rule)))
                result = {"from": a, "to": b, "min_ms": lower, "max_ms": upper}
            else:
                result = single(rule, row, lambda *args: issue(i, *args))
            digest(result)
            checks.append(dict(location=where, evidence=locations[i][1], values=result))
            if handoff.get("S13"):
                checks[-1]["sites"] = points
        except BAD as exc:
            issue(i, "缺失", f"参数或依据无法核实，{exc}", "按 M04 位号与网络补齐本行输入，核对手册版本、页码及工作点")
    if rows:
        for key in sorted(KINDS):
            if key not in used and not (isinstance(excluded.get(key), str) and excluded[key].strip()):
                issue(key, "缺失", "未覆盖审查类别", "补充检查行或提供不适用依据")
            if key in used and key in excluded:
                issue(key, "缺失", "审查与豁免冲突", "核实适用范围并移除冲突声明")
        for pin in sorted(set(pins)-covered):
            issue(pin+" · "+pins[pin], "缺失", "该引脚未纳入审查", "补齐手册约束或说明引脚不适用原因")
        times = record.get("times_ms", {})
        schedules = timing(edges, times, set(pins.values()), issue)
        for phase in ("on", "off"):
            events = times.get(phase, {}) if isinstance(times, dict) else {}
            rails = {r[k] for _, r in edges if r["phase"] == phase for k in ("from", "to")}
            if isinstance(events, dict):
                for rail in sorted(set(events)-rails):
                    issue(phase+" · "+rail, "缺失", "电源事件未纳入联合约束", "补充该轨对应的时序行")
    counts = {level: sum(item["severity"] == level for item in findings) for level in LEVELS}
    return {"data_kind": kind, "ready": not findings, "counts": counts, "findings": findings,
            "checks": checks, "feasible_ms": schedules, "not_applicable": excluded,
            "excluded_pins": record.get("excluded_pins", {}) if rows else {}}


def display(values):
    if isinstance(values, dict):
        return "，".join(k+"="+display(v) for k, v in values.items())
    if isinstance(values, list):
        return " / ".join(display(v) for v in values)
    return f"{values:.6g}" if isinstance(values, float) else str(values)


def report(result):
    lines = ["# 安全裕量审查单", "", "依据结构化手册摘录进行解析估算，仍须人工核对曲线、工况和实物。",
             "合成案例" if result["data_kind"] == "fixture" else "工程资料审查",
             "本轮审查通过" if result["ready"] else "待处理，暂缓放行"]
    for level in LEVELS:
        lines += ["", f"## {level}（{result['counts'][level]}）"]
        for item in result["findings"]:
            if item["severity"] == level:
                lines += [f"- {item['location']}　{item['symptom']}。依据为 {item['evidence']}。建议{item['patch']}。"]
    lines += ["", "## 计算与覆盖范围", ""]
    for check in result["checks"]:
        lines.append(f"- {check['location']}　{check['evidence']}　" + display(check["values"]))
    for key, title in (("feasible_ms", "时序窗口可行解 ms（不代表硬件实测）"),
                       ("not_applicable", "不适用项"), ("excluded_pins", "不适用引脚")):
        if result[key]:
            lines.append("- "+title+"　"+display(result[key]))
    return "\n".join(lines)+"\n"


def attach(state, review, record, folder):
    if record is None and not required(state):
        return
    result = assess(state, record or {})
    result["binding"] = binding(state, review)
    result["input_digest"] = digest(record)
    key = digest(result)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (key+".md")).write_text(report(result)+f"\n工程指纹 {result['binding']}\n"
                                      f"\n参数表指纹 {result['input_digest']}\n", encoding="utf8")
    review["handoff"]["S10"] = dict(result, digest=key)
    review["handoff"]["next"] = ["M10", "M11"] if result["ready"] else ["S10"]


def guard(state):
    review = state["drc_review"]
    result = (review.get("handoff") or {}).get("S10")
    if not result and not required(state):
        return None
    if (not result or result.get("ready") is not True or result.get("findings") != []
            or not result.get("checks") or result.get("data_kind") != review["data_kind"]
            or result.get("binding") != binding(state, review)
            or result.get("digest") != digest({k: v for k, v in result.items() if k != "digest"})):
        raise ValueError("S10 未完成、存在未决项或版本已变更，请重审")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("record", type=Path, nargs="?")
    p.add_argument("--example", type=Path, help="使用合成上游状态")
    p.add_argument("--report", action="store_true")
    args = p.parse_args()
    state = read_json(args.example or ROOT / ".eda-master/state.json")
    if args.example and state["schematic"]["data_kind"] != "fixture":
        p.error("案例仅允许 fixture")
    if not args.example and state.get("schematic", {}).get("data_kind") == "fixture":
        p.error("工程不可使用合成状态")
    record = read_json(args.record) if args.record else {}
    result = assess(state, record)
    print(report(result) if args.report else json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ready"] else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, *BAD) as exc:
        raise SystemExit("S10 暂停 " + str(exc)) from exc
