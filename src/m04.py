"""M04 原理图交接检查。按 M03 方案逐件清点，输出问题、追溯表及布局输入。"""

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys

from m02 import ROOT, read_json, text_value, timestamp
from m03 import assess
from m04_eda import native_check
import schematic_style


TITLE_FIELDS = ("project", "sheet", "company", "designer", "reviewer", "created",
                "updated", "material_code", "revision")
VISUAL_ITEMS = ("框线压字", "标注遮挡", "连线交叉", "疏密", "超图框", "清晰度")


def fingerprint(drawing):
    content = {k: v for k, v in drawing.items() if k not in ("visual", "fixture_erc", "auto_nc")}
    raw = json.dumps(content, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def inside(point, rect, strict=False):
    x, y = point
    left, top, right, bottom = rect
    if not all(type(n) in (int, float) and math.isfinite(n) for n in (*point, *rect)):
        raise ValueError("坐标必须是有限数字")
    if strict:
        return left < x < right and top < y < bottom
    return left <= x <= right and top <= y <= bottom


def contains(outer, box, strict=False):
    return (inside(box[:2], outer, strict) and inside(box[2:], outer, strict)
            and box[0] < box[2] and box[1] < box[3])


def touches(point, start, end):
    x, y = point
    x1, y1 = start
    x2, y2 = end
    return (min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2)
            and math.isclose((x-x1)*(y2-y1), (y-y1)*(x2-x1), abs_tol=1e-8))


def check_connections(page, issues):
    segments = [(wire["net"], a, b) for wire in page["wires"]
                for a, b in zip(wire["points"], wire["points"][1:]) if a != b]
    at = defaultdict(list)
    labels = set()
    for item in page["components"]:
        for number, pin in item["pins"].items():
            point = tuple(pin["point"])
            at[point].append(pin.get("net"))
            connected = {net for net, a, b in segments if touches(point, a, b)}
            if connected and connected != {pin.get("net")}:
                issues.append(f"{item['ref']}.{number} 接触异名导线或 NC 接线")
    for point, names in at.items():
        if len(set(names)) > 1 or (len(names) > 1 and None in names):
            issues.append(f"{page['name']} 同位置引脚网络冲突 {point}")
    for label in page["labels"]:
        anchor = tuple(label.get("anchor", [label["box"][0], label["box"][3]]))
        net = label["net"]
        if net not in at.get(anchor, ()) and not any(
                n == net and touches(anchor, a, b) for n, a, b in segments):
            issues.append(f"{page['name']}/{net} 标签锚点未接同名网络")
        labels.add((anchor, net))
    for item in page["components"]:
        for number, pin in item["pins"].items():
            net = pin.get("net")
            if not text_value(net):
                continue
            point = tuple(pin["point"])
            attached = any(n == net and touches(point, a, b) for n, a, b in segments)
            direct = (point, net) in labels or len(at[point]) > 1
            if not (attached or direct):
                issues.append(f"{item['ref']}.{number} 标有网络但缺少导线或标签接触")


def page_checks(page, drawing, index, issues):
    name = page["name"]
    title, frame = page["title"], page["frame"]
    if not text_value(name) or not text_value(page.get("uuid")) or page.get("paper") not in ("A4", "A5"):
        issues.append(f"{name} 图页标识或纸张规格不合规")
    if not contains(frame, frame):
        issues.append(f"{name} 图框边界无效")
    if (any(not text_value(title.get(k)) for k in TITLE_FIELDS)
            or title.get("sheet") != name or title.get("project") != drawing["project"]
            or title.get("revision") != drawing["revision"]
            or title.get("index") != index or title.get("total") != len(drawing["pages"])):
        issues.append(f"{name} 标题栏字段或页序不完整")
    try:
        if date.fromisoformat(title["created"]) > date.fromisoformat(title["updated"]):
            issues.append(f"{name} 更新日期早于创建日期")
    except (KeyError, TypeError, ValueError):
        issues.append(f"{name} 标题栏日期无效")
    if page.get("board") != drawing["board"]:
        issues.append(f"{name} 未关联同一目标板")
    if not page["modules"] or not page["components"]:
        issues.append(f"{name} 缺少功能模块或器件")
    for label, module in page["modules"].items():
        if (not re.search("[一-鿿]", label) or module.get("style") != "dashed"
                or not contains(frame, module["box"]) or module.get("font") != drawing["font"]):
            issues.append(f"{name}/{label} 中文标注、虚线框、字体或边界异常")
    for wire in page["wires"]:
        if len(wire["points"]) < 2 or not all(inside(p, frame) for p in wire["points"]):
            issues.append(f"{name}/{wire['net']} 连线缺点或超图框")
    for label in page["labels"]:
        box = label["box"]
        if not contains(frame, box):
            issues.append(f"{name}/{label['net']} 标签超图框")
        for module in page["modules"].values():
            left, top, right, bottom = module["box"]
            overlaps = box[0] < right and box[2] > left and box[1] < bottom and box[3] > top
            if overlaps and not contains(module["box"], box, strict=True):
                issues.append(f"{name}/{label['net']} 模块框压标签")


def trace_req(item, location, coverage, issues, critical=False):
    refs = item.get("req", [])
    if not isinstance(refs, list) or (critical and not refs):
        issues.append(f"{location} 缺少 REQ 标注")
        return
    for req in refs:
        if req in coverage:
            coverage[req].append(location)
        else:
            issues.append(f"{location} 引用未知需求 {req}")


def check_net(name, net, nets, issues):
    if not text_value(name) or re.fullmatch(r"(?:NET|N)[_-]?\d+", name, re.I) or " " in name:
        issues.append(f"{name} 网络名缺少语义")
    if net.get("active_low") and not name.endswith("_N"):
        issues.append(f"{name} 低有效网络需以 _N 结尾")
    if net.get("kind") == "clock" and not re.search(r"\d+(?:[.]\d+)?(?:[KMG](?:HZ)?|HZ)(?:_|$)", name, re.I):
        issues.append(f"{name} 时钟名缺少频率")
    if net.get("kind") == "differential" or net.get("pair") or name.endswith(("+", "-")):
        pair = net.get("pair")
        if not pair or pair == name or nets.get(pair, {}).get("pair") != name:
            issues.append(f"{name} 差分配对不完整")
    if net.get("kind") == "bus":
        if not net.get("branches") or any(b == name or b not in nets for b in net["branches"]):
            issues.append(f"{name} 总线缺少已命名分支")
    if net.get("high_current"):
        amps = net.get("current_a")
        if type(amps) not in (int, float) or not math.isfinite(amps) or amps <= 0:
            issues.append(f"{name} 缺少电流标注")
    if net.get("kind") in ("reset", "i2c") and not text_value(net.get("pull_ref")):
        issues.append(f"{name} 缺少上下拉依据")
    if net.get("kind") == "interface" and not text_value(net.get("protection_ref")):
        issues.append(f"{name} 缺少接口防护依据")
    if net.get("kind") == "adc_supply" and net.get("isolation") not in ("LDO", "LC", "磁珠"):
        issues.append(f"{name} ADC 电源缺少隔离措施")


def check_component(item, part, page, issues):
    ref = item["ref"]
    module = page["modules"].get(item.get("module"))
    if (not module or not contains(module["box"], item["box"], strict=True)
            or not contains(page["frame"], item["box"])):
        issues.append(f"{ref} 器件超图框或与模块框相交")
    if not re.fullmatch(r"[A-Za-z]+[1-9]\d*", ref):
        issues.append(f"{ref} 位号未标注")
    if (item.get("mpn") != part["mpn"] or item.get("package") != part["package"].strip().upper()
            or item.get("editor_ref") != part["editor_ref"]):
        issues.append(f"{ref} 型号、封装或库记录不符")
    if item.get("symbol") not in ("IEEE", "IEC", "custom"):
        issues.append(f"{ref} 符号来源不明")
    if item.get("symbol") == "custom" and not text_value(item.get("pin_review_ref")):
        issues.append(f"{ref} 自建符号缺少逐脚复核记录")
    if part.get("unit_pins") and item.get("unit_pins") != part["unit_pins"]:
        issues.append(f"{ref} 多部件器件的引脚分配与库不一致")
    if item.get("dense") and not text_value(item.get("fanout_note")):
        issues.append(f"{ref} 缺少扇出网络批注")
    properties = {"电阻": ("resistance", "power"), "电容": ("capacitance", "voltage")}
    for key in properties.get(part.get("category"), ()):
        if not text_value(item.get(key)):
            issues.append(f"{ref} 缺少属性 {key}")
    if set(item["pins"]) != set(part["pins"]["symbol"]):
        issues.append(f"{ref} 引脚清单与库不一致")


def check_pin(item, number, pin, pin_type, page, issues):
    location = f"{item['ref']}.{number}"
    module = page["modules"].get(item.get("module"))
    if not module or not inside(pin["point"], module["box"], strict=True):
        issues.append(f"{location} 引脚压框或超出模块")
    net, nc = pin.get("net"), pin.get("nc") is True
    if text_value(net) == nc:
        issues.append(f"{location} 裸露悬空或连网同时标 NC")
    if nc and not text_value(pin.get("nc_basis")):
        issues.append(f"{location} NC 缺少手册依据")
    pin_type = pin_type.strip().lower()
    if pin_type in ("nc", "no_connect") and not nc:
        issues.append(f"{location} 手册 NC 引脚须打叉")
    if pin.get("requires_bias") or pin.get("unused_input") or (nc and pin_type in ("input", "power_in")):
        if nc or not text_value(pin.get("bias_ref")) or not text_value(net):
            issues.append(f"{location} 输入脚须按手册定电平")
    if pin_type == "power_in":
        required = {100}
        if item.get("high_speed"):
            required.add(10000)
        if item.get("high_frequency"):
            required.add(1)
        if nc or not required.issubset(pin.get("decoupling_nf", [])) or not text_value(pin.get("group_ref")):
            issues.append(f"{location} 电源脚去耦组合或分组依据不完整")
    return location


def inspect(drawing, plan, manual):
    issues, nc_list = [], []
    coverage = {req: [] for req in plan["requirements_baseline"]}
    parts = {p["code"]: p for p in plan["parts"]}
    pages, nets = drawing["pages"], drawing["nets"]
    if not pages or not nets or not text_value(drawing["board"]) or not text_value(drawing["uuid"]):
        issues.append("原理图、目标板、图页或网络缺失")
    if not coverage or not all(text_value(req) for req in coverage):
        issues.append("缺少可追溯的需求编号")
    if drawing.get("major_change") and (not text_value(drawing.get("change_ref"))
            or not drawing.get("previous_revision") or drawing["revision"] == drawing["previous_revision"]):
        issues.append("重大修改需更新版本并附变更记录")
    if type(drawing["font"]) not in (int, float) or drawing["font"] <= 0:
        issues.append("模块字号无效")
    if drawing.get("annotated") is not True or drawing.get("board_source") != "schematic":
        issues.append("须完成位号标注并从原理图导入 PCB")
    if any(len({p[k] for p in pages}) != len(pages) for k in ("name", "uuid")):
        issues.append("图页名称或 UUID 重复")
    components, quantities = {}, Counter()
    used, labels = defaultdict(set), defaultdict(set)
    for index, page in enumerate(pages, 1):
        page_checks(page, drawing, index, issues)
        check_connections(page, issues)
        name = page["name"]
        for label in page["labels"]:
            labels[label["net"]].add(name)
            used[label["net"]].add(name)
        for wire in page["wires"]:
            used[wire["net"]].add(name)
        for item in page["components"]:
            ref, code = item["ref"], item["code"]
            if ref in components:
                issues.append(f"{ref} 位号重复")
            components[ref] = item
            quantities[code] += 1
            if code not in parts:
                issues.append(f"{ref} 不在 M02 清单")
                continue
            part = parts[code]
            check_component(item, part, page, issues)
            trace_req(item, ref, coverage, issues, part["critical"])
            types = {p["number"]: p["datasheet_type"] for p in manual["library_checks"][code]["pins"]}
            for number, pin in item["pins"].items():
                location = check_pin(item, number, pin, types.get(number, ""), page, issues)
                if pin.get("nc") is True:
                    nc_list.append(location)
                if text_value(pin.get("net")):
                    used[pin["net"]].add(name)
    for code, part in parts.items():
        if quantities[code] != part["quantity"]:
            issues.append(f"{code} 单板器件数量与 M02 不符")
    for name in sorted(set(used) - set(nets)):
        issues.append(f"{name} 网络未定义")
    if len({name.casefold() for name in nets}) != len(nets):
        issues.append("网络名仅大小写不同，需统一命名")
    supplies = {}
    for name, net in nets.items():
        check_net(name, net, nets, issues)
        trace_req(net, name, coverage, issues, net.get("critical"))
        if not used[name]:
            issues.append(f"{name} 网络未出现在图页")
        if len(used[name]) > 1 and labels[name] != used[name]:
            issues.append(f"{name} 跨页缺少同名标号或端口")
        if net.get("kind") in ("ground", "power", "adc_supply"):
            symbol = net.get("symbol")
            if not text_value(symbol) or symbol in supplies:
                issues.append(f"{name} 地或电压网络符号缺失或混用")
            supplies[symbol] = name
    if sum(n.get("kind") == "ground" for n in nets.values()) > 1 and not drawing.get("ground_plan"):
        issues.append("多地网络缺少单点连接方案")
    for req, targets in coverage.items():
        if not targets:
            issues.append(f"{req} 无原理图追溯对象")
    return issues, coverage, sorted(nc_list), components


def check_visual(drawing, digest, issues, risks):
    visual = drawing.get("visual", {})
    if visual.get("available") is False and text_value(visual.get("reason")):
        risks.append("当前环境无法视觉自检。已核对坐标，文字遮挡、线条疏密及渲染清晰度待复核。")
        return "geometry_only"
    if visual.get("available") is not True:
        issues.append("视觉能力尚未探测")
        return "unknown"
    if visual.get("approved") is not True or visual.get("fingerprint") != digest:
        issues.append("缺少预览导出授权或当前版本视觉证据")
        return "pending"
    for page in drawing["pages"]:
        evidence = visual.get("pages", {}).get(page["uuid"], {})
        if (not text_value(evidence.get("review_ref"))
                or not str(evidence.get("image", "")).lower().endswith((".png", ".svg"))
                or any(evidence.get(key) is not True for key in VISUAL_ITEMS)):
            issues.append(f"{page['name']} 视觉验收记录不完整或存在未解决问题")
    return "reviewed" if not issues else "pending"


def evaluate(context, plan, evidence, drawing, now, session=None, client="lceda-pro"):
    kind = plan["data_kind"]
    if kind not in ("fixture", "project") or drawing["data_kind"] != kind:
        raise ValueError("样例与工程数据不能混用")
    manual = assess(context, plan, evidence, now)
    if not manual["review_ready"]:
        return {"data_kind": kind, "review_ready": False, "handoff": None,
                "issues": ["M03 未放行", *manual["issues"]]}
    if drawing["proposal_id"] != manual["proposal_id"]:
        raise ValueError("原理图与 M03 方案编号不符")
    if kind == "project":
        saved = context["manual_review"]
        if (saved.get("review_ready") is not True or saved.get("proposal_id") != manual["proposal_id"]
                or saved.get("handoff") != manual["handoff"]
                or context["selection"]["confirmed_id"] != manual["proposal_id"]):
            raise ValueError("当前工程的 M03 交接与原理图输入不一致")
    wiring = drawing.get("wiring")
    if kind == "project" and not wiring and schematic_style.qa.mode.active():
        wiring = schematic_style.plan(drawing, "随便", announce=False)
    if kind == "project" and not wiring:
        return {"data_kind": kind, "review_ready": False, "handoff": None,
                "issues": ["请先选择原理图画法"], **schematic_style.question()}
    if wiring is not None and (not isinstance(wiring, dict) or wiring != schematic_style.plan(
            drawing, wiring.get("choice"), wiring.get("rules"), announce=False)):
        raise ValueError("原理图画法与当前接线计划不符，请按本版网表重新生成计划")
    digest = fingerprint(drawing)
    issues, coverage, nc_list, components = inspect(drawing, plan, manual)
    if wiring:
        for page in drawing["pages"]:
            schematic_style.verify_page(page, wiring, issues, touches)
    risks = []
    if drawing.get("authoring") == "M14":
        auto = drawing.get("auto_nc", {})
        if (auto.get("confirmed") is not True or auto.get("pins") != nc_list
                or auto.get("fingerprint") != digest):
            issues.append("autoNC 清单与实际引脚不符或缺少本版确认")
    capacitors = {p["code"] for p in plan["parts"] if p.get("category") == "电容"}
    for ref, item in components.items():
        for number, pin in item["pins"].items():
            if "decoupling_nf" not in pin:
                continue
            values = []
            refs=pin.get("capacitors", [])
            if len(set(refs)) != len(refs):
                issues.append(f"{ref}.{number} 去耦器件重复引用")
            for cap_ref in set(refs):
                cap = components.get(cap_ref, {})
                nets = {p.get("net") for p in cap.get("pins", {}).values()}
                if (cap.get("code") in capacitors and pin.get("net") in nets
                        and cap.get("group_ref") == pin.get("group_ref")
                        and any(drawing["nets"].get(n, {}).get("kind") == "ground" for n in nets)):
                    values.append(cap.get("value_nf"))
            from collections import Counter
            expected=pin["decoupling_nf"]
            if (any(type(v) not in (int,float) or v<=0 for v in [*expected,*values])
                    or Counter(expected)-Counter(values) or len(values)!=len(refs)):
                issues.append(f"{ref}.{number} 去耦器件、分组或电源地连接不符")

    violations = None
    if kind == "fixture":
        erc = drawing.get("fixture_erc", {})
        if erc.get("fingerprint") == digest:
            violations = erc.get("violations")
        else:
            issues.append("样例 ERC 记录与当前原理图版本不一致")
    elif session:
        violations = native_check(client, session, drawing)
    else:
        issues.append("实际工程需通过已绑定会话读取原生电气检查结果")
    error_count, warning_count = None, None
    if not isinstance(violations, list):
        issues.append("缺少有效的详细 ERC 记录")
    else:
        error_count = warning_count = 0
        for violation in violations:
            severity = violation.get("type") if isinstance(violation, dict) else None
            if severity == "warn":
                warning_count += 1
            elif severity in ("fatalError", "error"):
                error_count += 1
            else:
                issues.append("无法判定 ERC 条目级别")
        if error_count:
            issues.append(f"ERC 存在 {error_count} 项错误")
        if warning_count:
            risks.append(f"ERC 存在 {warning_count} 项警告，须核对明细")

    visual = "pending"
    if not issues:
        visual = check_visual(drawing, digest, issues, risks)
    result = {
        "data_kind": kind, "review_ready": not issues, "revision": drawing["revision"],
        "fingerprint": digest, "req_coverage": coverage, "nc_pins": nc_list,
        "erc": {"origin": "fixture" if kind == "fixture" else "SCH_Drc.check",
                "errors": error_count, "warnings": warning_count, "violations": violations},
        "visual": visual, "issues": issues, "risks": risks, "handoff": None,
    }
    if "边教边做" in context["collaboration_mode"]:
        result["teaching"] = [
            "本地去耦缩短瞬态电流回路。按手册和具体工况核对容值、频段及摆位。",
            "跨页标签通过同名网络连通。核对端口作用域和原生网表，避免同名误连。",
            "NC 叉标记录有意悬空的引脚。需要确定电平的输入仍须按手册连接。",
        ]
    if not issues:
        if manual["handoff"].get("S12"):
            from s12 import schematic
            if drawing.get("s12_id") != manual["handoff"]["S12"]["id"]:
                raise ValueError("S12 原理图变体与本次选型不符")
            schematic(manual["handoff"]["S12"],drawing,components)
        if manual["handoff"].get("S13"):
            from s13 import schematic as check_transfer
            check_transfer(manual["handoff"]["S13"],drawing,components)
        result["handoff"] = {
            **({"wiring": wiring} if wiring else {}),
            "next_module": "M15" if drawing.get("deep_power") else "M05",
            "board": drawing["board"],
            "schematic_uuid": drawing["uuid"],
            **({"component_codes": {ref:c["code"] for ref,c in components.items()},
                "manual_project": drawing.get("project"),
                "manual_pages": [
                    {"index": page["title"]["index"], "name": page["name"], "frame": page["frame"],
                     "modules": page["modules"], "components": [
                         {k: part[k] for k in ("ref","module","box","branch","text") if k in part}
                         for part in page["components"]]}
                    for page in drawing["pages"]],
                "page_info": [{"uuid": p["uuid"], "name": p["name"]} for p in drawing["pages"]]}
               if kind == "project" else {}),
            "proposal_id": manual["proposal_id"],
            "rigor_level": context["rigor_level"],
            "process": plan["process"],
            **({"S8": manual["handoff"]["S8"]} if manual["handoff"].get("S8") else {}),
            **({"S11": manual["handoff"]["S11"]} if manual["handoff"].get("S11") else {}),
            **({"S12": manual["handoff"]["S12"]} if manual["handoff"].get("S12") else {}),
            **({"S13": manual["handoff"]["S13"]} if manual["handoff"].get("S13") else {}),
            "pin_nets": {ref: {number: pin.get("net") for number, pin in item["pins"].items()}
                         for ref, item in components.items()},
            "pages": {p["name"]: list(p["modules"]) for p in drawing["pages"]},
            "networks": drawing["nets"],
            **({"applications": drawing["applications"]} if "applications" in drawing else {}),
            **({"isolation": True} if drawing.get("isolation") is True else {}),
            "packages": {ref: c["package"] for ref, c in components.items()},
            "placement_rules": manual["handoff"]["M05"],
        }
        if kind == "project" or "applications" in drawing:
            from s6 import detect
            topics = detect(drawing["nets"], drawing.get("applications", []))
            if set(topics) & {"industrial", "poe"} and drawing.get("isolation") is not True:
                raise ValueError("S6 工业隔离或 PoE 须声明 isolation 并执行 S1")
            result["S6_before_stack"] = topics
        programmable = any("mcu" in note for note in manual["handoff"]["M04"].values()) or any(
            p.get("programmable") is True or str(p.get("category") or p.get("role")).strip().upper()
            in {"MCU", "FPGA", "CPLD", "SOC", "主控", "单片机"} for p in plan["parts"])
        if kind == "project" or manual["handoff"].get("S13") or any("mcu" in note for note in manual["handoff"]["M04"].values()):
            result["handoff"]["programmable"] = programmable
            result["handoff"]["part_codes"] = {ref: c["code"] for ref, c in components.items()}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="*", help="依次为选型、研读和原理图记录")
    parser.add_argument("--example", action="store_true")
    parser.add_argument("--session", help="工程 CLI 会话 ID")
    parser.add_argument("--client", default="lceda-pro")
    from workflow import arguments, record as record_stage
    args = arguments(parser)
    context = read_json(ROOT / ".eda-master/state.json")
    if not args.example and context["manual_review"].get("review_ready") is not True:
        print(json.dumps({"stage": "等待 M03 工程放行", "review_ready": False,
                          "handoff": None}, ensure_ascii=False))
        return 2 if args.files else 0
    if len(args.files) != 3:
        parser.error("请提供 M02、M03 和 M04 三份输入")
    plan, evidence, drawing = map(read_json, args.files)
    if args.example:
        if plan["data_kind"] != "fixture" or args.session:
            raise ValueError("样例仅接受离线 fixture")
        context = plan["example_context"]
        now = timestamp(plan["example_time"])
    else:
        if plan["data_kind"] != "project":
            raise ValueError("工程检查仅接受 project")
        now = datetime.now(timezone.utc)
    if not args.example:
        from s1 import guard
        guard(context, 4, drawing)
    result = evaluate(context, plan, evidence, drawing, now, args.session, args.client)
    if args.record_state:
        record_stage(ROOT, context, 4, result)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if result["review_ready"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError,
            subprocess.SubprocessError) as exc:
        print(f"M04 数据或接口异常：{exc}", file=sys.stderr)
        sys.exit(1)
