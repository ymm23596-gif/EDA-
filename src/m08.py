"""M08 收尾检查与钢网开口候选复扫，工程入口只读。"""

import interactions as qa
import argparse
import hashlib
import json
import math
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

from shapely import Point
from shapely.affinity import translate
from shapely.errors import ShapelyError

from m02 import ROOT, read_json, text_value
from m05 import positive
from m06_geometry import polygon, xy
from m07_geometry import segment
from m08_dfm import copper_scan, pad_scan, silk_scan
from m08_eda import snapshot, verify
from m08_panel import inspect_panel

EVIDENCE = (
    "平面供电与大电流铜区",
    "铜分布与散热",
    "孤岛及死铜",
    "泪滴逐项覆盖",
    "极性与检修方向",
    "钢网及贴装",
    "波峰焊阴影",
    "地平面完整性",
    "封装实物与外壳干涉",
    "FCT接入",
    "JTAG插拔",
)
ORDER = ("teardrops", "pour", "rebuild", "drc")


def fingerprint(s, r):
    data = {k: v for k, v in r.items() if k not in ("review", "change")}
    return hashlib.sha256(json.dumps([s, data], sort_keys=True, allow_nan=False).encode()).hexdigest()


def source(u, r):
    if u.get("review_ready") is not True or u.get("issues") or not u.get("handoff"):
        raise ValueError("M07 尚未放行")
    s = u["handoff"]["M08"]
    if (
        u["data_kind"] not in ("fixture", "project")
        or r["data_kind"] != u["data_kind"]
        or not text_value(r["revision"])
        or r["pcb_uuid"] != s["pcb_uuid"]
        or not text_value(u["routing_digest"])
        or r["routing_digest"] != u["routing_digest"]
        or s["routing_digest"] != u["routing_digest"]
        or not text_value(s["layout_digest"])
        or not text_value(s["pcb_uuid"])
        or s["layout_digest"] != u["layout_digest"]
        or s["rigor_level"] not in ("L1", "L2", "L3")
        or s["rebuild_copper"] is not True
    ):
        raise ValueError("板标识、级别、类别或上游版本不匹配")
    return s


def production(s, r, add):
    fab = r["fabrication"]
    stack = s["stack"]
    layers = stack["layers"]
    thickness = s["process"]["thickness_mm"]
    if (
        fab["thickness_mm"] != thickness
        or not text_value(fab["material"])
        or not text_value(fab.get("factory_ref"))
        or (thickness != 1.6 and not text_value(fab.get("exception_ref")))
    ):
        add("板厚、基材或板厂确认", "工艺")
    for idx, l in enumerate(layers, 1):
        if not any(
            math.isclose(l["copper_mm"], oz * 0.035, abs_tol=1e-6) for oz in (1, 1.5, 2)
        ) and not text_value(fab.get("exception_ref")):
            add("非标准铜厚缺确认", f"L{idx}")
    rows = []
    for n, rule in s["rules"]["impedance"].items():
        route = s["routes"][n]
        for i in sorted({t["layer"] for t in route["tracks"]}):
            ref = layers[i - 1].get("reference")
            if not ref or (i != rule["layer"] and not text_value(route.get("layer_impedance_ref"))):
                add("阻抗层缺依据", f"L{i}", net=n)
            rows.append(
                {
                    "net": n,
                    "layer": i,
                    "reference": ref,
                    "target_ohm": rule["target_ohm"],
                    "tolerance_pct": rule["tolerance_pct"],
                    "width_mm": rule["width_mm"],
                    "spacing_mm": rule.get("spacing_mm"),
                }
            )
    if rows and (
        type(fab.get("coupon_required")) is not bool
        or fab["coupon_required"]
        and not text_value(fab.get("coupon_ref"))
    ):
        add("阻抗测试条待核实", "工艺")
    return {"stack": stack, "fabrication": fab, "impedance": rows}


def assembly(s, r, add):
    for name, part in s["parts"].items():
        package = r["packages"].get(name, {})
        if any(not text_value(package.get(k)) for k in ("ipc7351", "datasheet", "physical_ref")):
            add("封装核对缺依据", name)
        if package.get("height_mm") is None or positive(package["height_mm"], "器件高度") > positive(
            package["limit_mm"], "限高"
        ):
            add("限高不符", name)
        if part.get("bga") and not text_value(package.get("xray_ref")):
            add("BGA 缺 X-ray 计划", name)
        if part.get("role") in ("diode", "electrolytic") and name not in r["polarized"]:
            add("极性件漏登", name)
    board = polygon(s["keepouts"]["outline"])
    required = set(s["priority"]) | {
        n for n, spec in s["networks"].items() if spec.get("critical") or spec.get("pair")
    }
    tested = set()
    terminals = []
    for p in r["test_points"]:
        n = p["net"]
        point = Point(xy(p["xy"]))
        if (
            n not in s["networks"]
            or not board.covers(point.buffer(positive(p["diameter_mm"], "测试点") / 2))
            or p["diameter_mm"] < 1
            or p["ict"] is not True
        ):
            add("ICT 测试点不合格", "TP", point, n)
        if s["networks"].get(n, {}).get("pair"):
            ends = [xy(pad["xy"]) for pad in s["routes"][n]["pads"]]
            if xy(p["xy"]) not in ends and not (
                p.get("type") == "coupler" and text_value(p.get("coupler_ref"))
            ):
                add("差分中途引出测试点", "TP", point, n)
        if p.get("type") == "coupler" and not text_value(p.get("coupler_ref")):
            add("耦合结构缺依据", "TP", point, n)
        if n in s["routes"] and p.get("type") != "coupler":
            net = s["routes"][n]
            if not any(segment(t)[0].distance(point) < 1e-6 for t in net["tracks"]) and not any(
                xy(item["xy"]) == xy(p["xy"]) for item in net["pads"] + net["vias"]
            ):
                add("测试点未落在同网铜上", "TP", point, n)
        radius = p["diameter_mm"] / 2
        if any(point.distance(other) < radius + size for other, size in terminals):
            add("测试点重叠", "TP", point, n)
        terminals.append((point, radius))
        tested.add(n)
    for n in sorted(required - tested):
        add("关键网络缺 ICT 点", "TP", net=n)


def scan(s, r):
    issues = []

    def add(code, obj, point=None, net=None):
        issues.append(
            {
                "code": code,
                "object": obj,
                "net": net,
                "xy_mm": [round(point.x, 5), round(point.y, 5)] if point is not None else None,
            }
        )

    if not text_value(r.get("geometry_ref")):
        add("几何配准缺失", "DFM")
    positive(r["large_area_mm2"], "大铜面阈值")
    features, windows, volumes = pad_scan(s, r, add)
    ratios = copper_scan(s, r, features, add)
    silk_scan(s, r, features + windows, add)
    assembly(s, r, add)
    prod = production(s, r, add)
    panel = None
    if s["rigor_level"] != "L1":
        panel = r.get("panel")
        if not panel:
            add("缺拼板参数", "拼板")
        else:
            inspect_panel(panel, s["process"]["thickness_mm"], add)
    return {
        "issues": issues,
        "stencil": volumes,
        "copper_pct": ratios,
        "production": prod,
        "panel": panel,
    }


def proposals(s, r, dfm):
    """在已批准的钢网尺寸与丝印位移集合内排序，逐一复扫，不改铜层或封装。"""
    process = r["stencil"]
    if not all(text_value(process.get(k)) for k in ("electrical_ref", "mechanical_ref", "cost_ref")):
        return []
    affected = sorted(
        {p["object"] for p in dfm["issues"] if p["code"] in ("钢网面积比", "锡量越界", "开口超焊盘")}
        | {
            k
            for p in dfm["issues"]
            if p["code"] in ("立碑风险", "钢网桥连")
            for k in p["object"].split("/")
            if k in r["pads"]
        }
    )
    if not affected and any(p["code"] in ("丝印压焊盘或孔", "同面丝印重叠") for p in dfm["issues"]):
        choices = []
        for i, t in enumerate(r["silk"]):
            for dx, dy in sorted({xy(x) for x in t.get("allowed_offsets_mm", [])}):
                trial = deepcopy(r)
                moved = translate(polygon(t["box"]), xoff=dx, yoff=dy)
                coords = [list(q) for q in moved.exterior.coords]
                trial["silk"][i]["box"] = coords
                if not scan(s, trial)["issues"]:
                    choices.append(
                        {
                            "silk_index": i,
                            "text": t["text"],
                            "box": coords,
                            "offset_mm": [dx, dy],
                            "change_mm": round(math.hypot(dx, dy), 6),
                        }
                    )
        choices.sort(key=lambda c: c["change_mm"])
        return [dict(c, option=key, recommended=key == "A") for c, key in zip(choices, "ABC")]
    if not affected:
        return []
    choices = []
    for dims in sorted({xy(x) for x in process["allowed_mm"]}):
        if min(dims) <= 0:
            continue
        trial = deepcopy(r)
        for key in affected:
            trial["pads"][key]["aperture_mm"] = list(dims)
        result = scan(s, trial)
        if result["issues"]:
            continue
        distance = sum(math.dist(r["pads"][k]["aperture_mm"], dims) for k in affected)
        choices.append(
            {
                "pads": affected,
                "aperture_mm": list(dims),
                "change_mm": round(distance, 6),
                "estimates": {k: result["stencil"][k] for k in affected},
            }
        )
    choices.sort(key=lambda c: c["change_mm"])
    return [dict(c, option=letter, recommended=letter == "A") for c, letter in zip(choices, "ABC")]


def assess(u, r, snap=None, before=None):
    s = source(u, r)
    if s.get("S5"):
        from s5 import finish as flex_finish
        flex_finish(s["S5"], r, s["routes"])
    dfm = scan(s, r)
    if s.get("S6"):
        from s6 import finish as topic_finish
        dfm["S6"] = {"plan": s["S6"], "group_skew_mil": s["group_skew_mil"],
                     "thermal": topic_finish(s["S6"], r)}
    issues = list(dfm["issues"])

    def block(code, obj):
        issues.append({"code": code, "object": obj})

    if u["data_kind"] == "project":
        verify(s, r, snap, block)
    digest = fingerprint(s, r)
    events = r["events"]
    if [e["step"] for e in events] != list(ORDER) or any(
        e.get("routing_digest") != s["routing_digest"]
        or not text_value(e.get("ref"))
        or e.get("ok") is not True
        for e in events
    ):
        block("泪滴、铺铜、重建与 DRC 顺序或版本不符", "工序")
    if type(r.get("drc_errors")) != int or r["drc_errors"] != 0:
        block("DRC 未清零", "DRC")
    review = r.get("review", {})
    if review.get("digest") != digest or not text_value(review.get("ref")):
        block("本版复核指纹过期或缺失", "复核")
    for item in EVIDENCE:
        if not text_value(review.get("checks", {}).get(item)):
            block("复核依据缺失", item)
    candidates = proposals(s, r, dfm)
    comparison = None
    if before is not None or r.get("change") is not None:
        if before is None:
            block("微调缺原始输入", "复扫")
        else:
            source(u, before)
            old = scan(s, before)
            choice = r.get("change") or {}
            selected = qa.resolve(choice.get("option"), "A", "优先选择满足约束且改动较小的候选")
            option = next(
                (c for c in proposals(s, before, old) if c["option"] == selected), None
            )
            comparison = {
                "before": old["issues"],
                "after": dfm["issues"],
                "before_digest": fingerprint(s, before),
                "metrics": {
                    key: {"before": old["stencil"][key], "after": dfm["stencil"][key]}
                    for key in old["stencil"]
                    if key in dfm["stencil"] and old["stencil"][key] != dfm["stencil"][key]
                },
                "after_digest": digest,
                "option": option,
                "resolved": False,
            }
            if (
                not option
                or (not text_value(choice.get("user_ref")) and not (qa.mode.active() and selected=="A"))
                or not text_value(choice.get("execution_ref"))
                or choice.get("before_digest") != comparison["before_digest"]
                or r["revision"] == before["revision"]
                or r["stencil"] != before["stencil"]
            ):
                block("微调方案、确认或执行记录不符", "复扫")
            else:
                expected = deepcopy(before["pads"])
                for k in option.get("pads", []):
                    expected[k]["aperture_mm"] = option["aperture_mm"]
                if expected != r["pads"]:
                    block("实测开口与所选方案不符", "复扫")
                if "silk_index" in option:
                    i = option["silk_index"]
                    if (
                        len(r["silk"]) <= i
                        or r["silk"][i]["text"] != option["text"]
                        or not polygon(r["silk"][i]["box"]).equals(polygon(option["box"]))
                    ):
                        block("实测丝印位置与方案不符", "复扫")
    probes = None
    if not issues and "probe_datum_ref" in r:
        from dft import prepare
        try:
            probes = prepare(s, r)
        except ValueError as exc:
            block(str(exc), "DFT")
    ready = not issues
    if comparison:
        comparison["resolved"] = ready
    handoff = None
    if ready:
        handoff = {
            "M09": {
                **({"S6": dfm["S6"]} if s.get("S6") else {}),
                **({"S5": s["S5"]} if s.get("S5") else {}),
                "rigor_level": s["rigor_level"],
                "readback_sha256": r.get("readback_sha256"),
                "silk": r["silk"],
                "pcb_uuid": s["pcb_uuid"],
                "finish_digest": digest,
                "routing_digest": s["routing_digest"],
                "risks": s["risks"],
                "rebuild_copper": False,
            },
            "M11": {**({"probes": probes} if probes else {}), "panel": dfm["panel"], "production": dfm["production"], "finish_digest": digest},
        }
    return {
        "data_kind": u["data_kind"],
        "revision": r["revision"],
        "finish_digest": digest,
        "routing_digest": s["routing_digest"],
        "review_ready": ready,
        "issues": issues,
        "dfm": dfm,
        "suggestions": candidates,
        **(({"automatic_choice":"A"} if qa.mode.active() else {"options": qa.options([c["option"] for c in candidates] + ["其它"])}) if candidates else {}),
        "comparison": comparison,
        "handoff": handoff,
    }


def report(result):
    scope = "合成案例" if result["data_kind"] == "fixture" else "工程复核"
    status = "通过" if result["review_ready"] else "待处理"
    lines = [f"# 板级收尾复核 · {scope} · {result['revision']}", "", f"复核状态为{status}。"]
    comp = result["comparison"]
    if comp:
        lines.extend(
            [
                "",
                "## DFM 复扫前后对照",
                "",
                "| 焊盘 | 调整前面积比 | 调整后面积比 | 调整前体积 mm³ | 调整后体积 mm³ |",
                "| --- | ---: | ---: | ---: | ---: |",
            ]
        )
        for k, v in comp["metrics"].items():
            old, new = v["before"], v["after"]
            lines.append(
                f"| {k} | {old['ratio']} | {new['ratio']} | {old['volume_mm3']} | {new['volume_mm3']} |"
            )
        lines.extend(
            [
                "",
                f"调整前有 {len(comp['before'])} 项 DFM 问题，复扫剩余 {len(comp['after'])} 项。体积为矩形开口几何估算。",
            ]
        )
    if result["suggestions"]:
        lines.append(qa.OPTION)
    for c in result["suggestions"]:
        star = " ⭐" if c["recommended"] else ""
        description = (
            f"{'、'.join(c['pads'])}　候选开口 {c['aperture_mm'][0]} × {c['aperture_mm'][1]}"
            if "pads" in c
            else f"{c['text']}　丝印位移 {c['offset_mm']}"
        )
        lines.append(f"- {c['option']}{star}　{description} mm")
    for row in result["issues"]:
        lines.append(f"- {row['object']}　{row['code']}")
    prod = result["dfm"]["production"]
    fab = prod["fabrication"]
    lines.extend(
        [
            "",
            "## 阻抗控制记录",
            "",
            f"{fab['material']}，板厚 {fab['thickness_mm']} mm。板厂依据为{fab['factory_ref']}。",
            "",
            "| 网络 | 目标 Ω | 公差 % | 层 | 线宽 mm | 线距 mm | 参考层 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for x in prod["impedance"]:
        lines.append(
            "| "
            + " | ".join(
                str(x[k]) if x[k] is not None else "—"
                for k in (
                    "net",
                    "target_ohm",
                    "tolerance_pct",
                    "layer",
                    "width_mm",
                    "spacing_mm",
                    "reference",
                )
            )
            + " |"
        )
    lines.extend(["", "| 层 | 类型 | 铜厚 mm | 与下一层介质厚度 mm |", "| ---: | --- | ---: | ---: |"])
    for i, l in enumerate(prod["stack"]["layers"]):
        gaps = prod["stack"]["gaps_mm"]
        gap = gaps[i] if i < len(gaps) else "—"
        lines.append(f"| {i + 1} | {l['role']} | {l['copper_mm']} | {gap} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, nargs="?")
    parser.add_argument("--example", type=Path, metavar="M07")
    parser.add_argument("--before", type=Path)
    parser.add_argument("--snapshot", action="store_true")
    parser.add_argument("--table", action="store_true")
    parser.add_argument("--session")
    parser.add_argument("--client", default="lceda-pro")
    from workflow import arguments, record as record_stage
    args = arguments(parser)
    snap = None
    if args.example:
        u = read_json(args.example)
        u = u.get("fixture", u)
        if args.session or args.snapshot or u["data_kind"] != "fixture":
            parser.error("案例只接收 fixture")
    else:
        state = read_json(ROOT / ".eda-master/state.json")
        u = state["routing"]
        if u.get("review_ready") is not True:
            print(
                json.dumps(
                    {"stage": "等待实际工程 M07 放行", "review_ready": False, "handoff": None},
                    ensure_ascii=False,
                )
            )
            return 2 if args.record or args.snapshot else 0
        s = u["handoff"]["M08"]
        layout = state["layout"]
        if (
            u["data_kind"] != "project"
            or layout.get("data_kind") != "project"
            or layout.get("review_ready") is not True
            or u["layout_digest"] != layout["layout_digest"]
            or s["routing_digest"] != u["routing_digest"]
            or s["layout_digest"] != layout["layout_digest"]
            or s["rigor_level"] != state["rigor_level"]
            or s["pcb_uuid"] != layout["handoff"]["M07"]["pcb_uuid"]
            or s.get("S5") != layout["handoff"]["M07"].get("S5")
            or s.get("S6") != layout["handoff"]["M07"].get("S6")
            or any(
                s[k] != layout["handoff"]["M07"][k]
                for k in (
                    "rules",
                    "stack",
                    "process",
                    "parts",
                    "keepouts",
                    "networks",
                    "native_positions",
                )
            )
        ):
            raise ValueError("实际工程与交接不符")
        if not args.session:
            parser.error("请指定当前会话")
        snap = snapshot(args.client, args.session, s)
        if args.snapshot:
            print(json.dumps(snap, ensure_ascii=False, indent=2))
            return 0
    if not args.record:
        parser.error("需要收尾记录")
    record = read_json(args.record)
    if not args.example:
        from s1 import guard
        guard(state, 8, record)
    result = assess(u, record, snap, read_json(args.before) if args.before else None)
    if args.record_state:
        record_stage(ROOT, state, 8, result)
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
        print(f"M08 输入或接口异常：{exc}", file=sys.stderr)
        sys.exit(1)
