"""M07 布线复核。真实工程只读，检查后按版本交接。"""

import interactions as qa
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from shapely.errors import ShapelyError

from m02 import ROOT, number, read_json, text_value
from m07_eda import snapshot, verify_native
from m07_geometry import Geometry, fast
from m07_rules import differential, signals

VISUAL = ("转角一致性", "包地完整性", "丝印排列", "局部拥挤", "泪滴效果")
CHECKS = (
    "网表与焊盘",
    "优先级与分支",
    "0402对称及密脚出线",
    "参考面与回流",
    "孔壁与环宽",
    "K14适用项",
    "泪滴计划",
    "边缘屏蔽与包地",
)


def digest(upstream, record):
    data = {k: v for k, v in record.items() if k not in ("review", "visual", "decision")}
    raw = json.dumps([upstream, data], allow_nan=False, sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()


def rank(spec):
    if fast(spec) or spec.get("critical") or spec["kind"] in ("clock", "reset", "analog", "crystal"):
        return 1
    if spec["kind"] in ("power", "ground"):
        return 2
    return 3 if spec.get("dense") else 4


def benchmark(metrics, baseline, issues):
    rows = []
    for key, measurement in metrics.items():
        values = measurement if isinstance(measurement, dict) else {"": measurement}
        old = baseline.get(key, {}) if baseline else {}
        if not isinstance(measurement, dict):
            old = {"": baseline.get(key)} if baseline else {}
        if baseline and set(values) != set(old):
            issues.append(f"{key} 基线网络不匹配")
        for n, actual in values.items():
            previous = old.get(n)
            if baseline and previous is None:
                issues.append(f"{key} 基线缺项")
            diff = None if previous is None else round(actual - float(number(previous, key)), 6)
            rows.append(
                {
                    "metric": key,
                    "net": n,
                    "previous": previous,
                    "actual": actual,
                    "delta": diff,
                    "worse": diff is not None and (diff < 0 if key == "coverage_pct" else diff > 0),
                }
            )
    return rows


def report(result):
    names = {
        "coverage_pct": "布通率 (%)",
        "via_count": "过孔总数",
        "layer_changes": "换层次数",
        "stub_mil": "最大残桩 (mil)",
        "pair_skew_mil": "对内偏差 (mil)",
    }
    kind = "合成案例" if result["data_kind"] == "fixture" else "工程记录"
    status = "通过" if result["review_ready"] else "待处理"
    rows = [
        f"# 布线量化对标表 · {kind} · {result['revision']}",
        "",
        f"复核状态为{status}。变化值按当前值减基线计算。",
        "",
        "| 指标 | 网络 | 基线 | 当前 | 变化 | 退步 |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for item in result["benchmark"]:
        cells = [
            names[item["metric"]],
            item["net"] or "全板",
            item["previous"],
            item["actual"],
            item["delta"],
            "是" if item["worse"] else "否",
        ]
        rows.append(
            "| " + " | ".join("—" if v is None else str(v).replace("|", "&#124;") for v in cells) + " |"
        )
    for title, key in (
        ("人工复核点", "manual_checks"),
        ("待处理项", "issues"),
        ("决策选项", "choices"),
        ("风险", "risks"),
    ):
        if result[key]:
            rows.extend(["", "## " + title, ""])
            rows.extend("- " + str(item) for item in result[key])
    return "\n".join(rows)


def evidence(record, fingerprint, checks, issues, risks):
    for key, names in (("review", checks), ("visual", VISUAL)):
        r = record.get(key, {})
        if key == "visual":
            if r.get("available") is False and text_value(r.get("reason")):
                risks.append("当前环境无法视觉自检，待核对" + "、".join(names) + "。" + r["reason"])
                continue
            if r.get("available") is not True:
                issues.append("预览不可用原因缺失")
        if r.get("fingerprint") != fingerprint or not text_value(r.get("ref")):
            issues.append(f"{key} 缺本版复核依据或指纹过期")
        for name in names:
            if r.get("checks", {}).get(name) is not True:
                issues.append(f"{name} 未复核")


def assess(upstream, record, snap=None):
    if upstream.get("review_ready") is not True or not upstream.get("handoff"):
        raise ValueError("M06 尚未放行")
    s = upstream["handoff"]["M07"]
    if any(not isinstance(row,dict) or row.get("level")!="风险" for row in upstream.get("issues",[])):
        raise ValueError("M06 存在未处置的缺陷或缺失")
    kind = upstream["data_kind"]
    if (
        kind not in ("fixture", "project")
        or record["data_kind"] != kind
        or not text_value(record["revision"])
        or not text_value(s["layout_digest"])
        or upstream["layout_digest"] != s["layout_digest"]
        or s["layout_digest"] != record["layout_digest"]
        or record["pcb_uuid"] != s["pcb_uuid"]
    ):
        raise ValueError("类别、版本、PCB 或布局指纹不符")
    if kind == "project":
        verify_native(snap, s, record)
    nets, routes = s["networks"], record["routes"]
    if s.get("S12") and (routes != s["S12"]["routes"] or record.get("s12_id") != s["S12"]["id"]):
        raise ValueError("S12 走线与已确认的局部改版不符")
    expected = {v for pins in s["pin_nets"].values() for v in pins.values() if v}
    if not expected or expected != set(routes) or set(nets) != expected:
        raise ValueError("网络清单与 M06 不符")
    if s.get("S11"):
        from s11 import check_arrays
        check_arrays(s, routes)
    fingerprint = digest(upstream, record)
    issues, risks = [], list(s["risks"])
    order = record["order"]
    ranks = [rank(nets[n]) for n in order]
    if (
        sorted(order) != sorted(expected)
        or ranks != sorted(ranks)
        or [n for n in order if n in s["priority"]] != s["priority"]
    ):
        issues.append("布线优先级与 M06 或 K8 不符")
    fanout = []
    if s.get("S3") or kind == "project":
        from s3 import routing as check_fanout
        fanout = check_fanout(s, routes)
    g = Geometry(s, issues)
    g.bga_vias = {(row["net"], tuple(row["via_xy"]), *row["span"]) for row in fanout if "via_xy" in row}
    lengths, connected = {}, []
    for n, route in routes.items():
        done, lengths[n] = g.net(n, route)
        if done:
            connected.append(n)
    g.spacing(routes)
    if s.get("S5"):
        from s5 import routing as flex_routing
        flex_routing(s["S5"], record)
    manual = []
    if kind == "project" and any(r.get("automatic") is True for r in routes.values()):
        consent = record.get("routingApproval")
        if not (
            isinstance(consent, dict)
            and consent.get("explicit") is True
            and consent.get("scope") == "whole-board"
            and consent.get("pcb_uuid") == s["pcb_uuid"]
            and text_value(consent.get("user_ref"))
        ):
            issues.append("自动布线缺少本次用户明确请求或与 PCB 不符，不能以全自动模式代替")
    for n, route in routes.items():
        spec = nets[n]
        if type(route.get("automatic")) is not bool:
            issues.append(f"{n} 需注明是否自动布线")
        signals(n, route, g, issues)
        if route.get("automatic") is True and (
            spec.get("pair") or fast(spec) or spec.get("length_group") or "meander" in route
        ):
            manual.append(n + " 自动布线等长、耦合与回流")
    skew = differential(g, routes, lengths, issues)
    if s.get("S6"):
        from s6 import routing as topic_routing
        group_skew = topic_routing(s["S6"], record)
    interfaces = {}
    if s.get("S4") or kind == "project":
        from s4 import plan, routing as review_interfaces
        try:
            ports = plan(s, {**s, "s4": s.get("S4", {})})
            interfaces = review_interfaces(ports, record, nets)
        except ValueError as exc:
            issues.append(str(exc))
    metrics = {
        "coverage_pct": round(100 * len(connected) / len(nets), 6),
        "via_count": len(g.vias),
        "layer_changes": {n: len(routes[n]["vias"]) for n in nets if rank(nets[n]) == 1},
        "stub_mil": {
            n: max((v["stub_mil"] for v in routes[n]["vias"]), default=0) for n in nets if fast(nets[n])
        },
        "pair_skew_mil": skew,
    }
    base = record["baseline"]
    if not base and not text_value(record.get("first_run_ref")):
        issues.append("需工程基线或首版依据")
    table = benchmark(metrics, base, issues)
    options = []
    if any(row["worse"] for row in table):
        d = record.get("decision", {})
        if qa.delegated(d.get("choice")) or (d.get("choice") is None and qa.mode.active()):
            qa.resolve(d.get("choice"), "重优化", "布线指标未达到原基线")
            issues.append("按委托重优化，完成后重新核对基线")
        elif (
            d.get("choice") == "B"
            and text_value(d.get("reason"))
            and text_value(d.get("user_ref"))
            and d.get("fingerprint") == fingerprint
        ):
            risks.append("已确认指标退步：" + d["reason"])
        else:
            issues.append("布线指标劣于工程基线，等待用户选择")
            options = qa.options(["A 重优化 ⭐", "B 接受并记录原因", "C 其它"])
    evidence(record, fingerprint, (*CHECKS, *manual), issues, risks)
    if (
        not isinstance(record["pours"], list)
        or not set(record["pours"]) <= expected
        or not isinstance(record["silkscreen"], list)
    ):
        issues.append("M08 铺铜或丝印清单无效")
    handoff = None
    if not issues:
        handoff = {
            "M08": {
                **({"S6": s["S6"], "group_skew_mil": group_skew} if s.get("S6") else {}),
                **({"S5": s["S5"]} if s.get("S5") else {}),
                "pcb_uuid": s["pcb_uuid"],
                "routing_digest": fingerprint,
                "layout_digest": s["layout_digest"],
                "routes": record["routes"],
                "registration": record.get("registration"),
                "readback_sha256": record.get("readback_sha256"),
                "netlist_sha256": hashlib.sha256(snap["data"]["netlist"].encode()).hexdigest()
                if kind == "project"
                else None,
                **{
                    k: s[k]
                    for k in (
                        "rigor_level",
                        "stack",
                        "networks",
                        "rules",
                        "process",
                        "keepouts",
                        "parts",
                        "native_positions",
                        "priority",
                    )
                },
                "pours": record["pours"],
                "silkscreen": record["silkscreen"],
                "rebuild_copper": True,
                "risks": risks,
            }
        }
    return {
        "data_kind": kind,
        "revision": record["revision"],
        "routing_digest": fingerprint,
        **({"S3": fanout} if fanout else {}),
        **({"S4": interfaces} if interfaces else {}),
        "layout_digest": s["layout_digest"],
        "review_ready": not issues,
        "issues": list(dict.fromkeys(issues)),
        "risks": risks,
        "manual_checks": manual,
        "connected": connected,
        "length_mm": {n: round(v, 6) for n, v in lengths.items()},
        "metrics": metrics,
        "benchmark": table,
        "choices": options,
        "rebuild_copper": True,
        "handoff": handoff,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, nargs="?")
    parser.add_argument("--example", type=Path, metavar="M06")
    parser.add_argument("--client", default="lceda-pro")
    parser.add_argument("--session")
    parser.add_argument("--snapshot", action="store_true")
    parser.add_argument("--table", action="store_true", help="输出 Markdown 布线量化对标表")
    parser.add_argument("--k14", action="store_true", help="查看用户提供的 K14 起点值")
    from workflow import arguments, record as record_stage
    args = arguments(parser)
    if args.k14:
        body = (ROOT / "modules/M07.md").read_text(encoding="utf-8-sig")
        print(next(line for line in body.splitlines() if line.startswith("13.K14")))
        return 0
    snap = None
    if args.example:
        upstream = read_json(args.example)
        if args.session or args.snapshot or upstream["data_kind"] != "fixture":
            parser.error("离线模式仅使用合成数据")
    else:
        state = read_json(ROOT / ".eda-master/state.json")
        upstream = state["layout"]
        if upstream.get("review_ready") is not True:
            print(
                json.dumps(
                    {"stage": "等待实际工程 M06 放行", "review_ready": False, "handoff": None},
                    ensure_ascii=False,
                )
            )
            return 2 if args.record or args.snapshot else 0
        s, pcb = upstream["handoff"]["M07"], state["pcb_preflight"]
        if (
            upstream["data_kind"] != "project"
            or pcb.get("data_kind") != "project"
            or pcb["review_ready"] is not True
            or upstream["fingerprint"] != pcb["fingerprint"]
            or any(s[k] != v for k, v in pcb["handoff"]["M07"].items())
            or any(
                s[k] != pcb["handoff"]["M06"][k]
                for k in ("pin_nets", "pcb_uuid", "networks", "stack", "timing", "rigor_level")
            )
            or s["rigor_level"] != state["rigor_level"]
        ):
            raise ValueError("M05 与 M06 交接不匹配")
        if not args.session:
            parser.error("工程入口需 --session")
        snap = snapshot(args.client, args.session, s)
        if args.snapshot:
            print(json.dumps(snap, ensure_ascii=False, indent=2))
            return 0
    if not args.record:
        parser.error("需要布线记录")
    record = read_json(args.record)
    if (
        not args.example
        and state.get("routing", {}).get("metrics")
        and record["baseline"] != state["routing"]["metrics"]
    ):
        raise ValueError("工程基线与上次布线记录不符")
    if not args.example:
        from s1 import guard
        guard(state, 7, record)
        from s2 import guard as emc_guard
        emc = emc_guard(state, 7, record)
    result = assess(upstream, record, snap)
    if not args.example and emc:
        result["S2"] = emc
    if args.record_state:
        record_stage(ROOT, state, 7, result)
    print(
        report(result)
        if args.table
        else json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    )
    return 0 if result["review_ready"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        ArithmeticError,
        ShapelyError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"M07 输入或接口异常：{exc}", file=sys.stderr)
        sys.exit(1)
