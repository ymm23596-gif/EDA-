"""根据 M04 交接和板厂证据检查 PCB 前置条件，输出 M06/M07 输入。"""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import sys

from m02 import ROOT, number, read_json, text_value
from m05_eda import readback


def positive(x, field):
    value = float(number(x, field))
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{field} 必须是有限正数")
    return value


def protocol_ohms(protocol):
    """仅对声明了协议的差分网络检查，网名不作为协议依据。"""
    key = str(protocol or "").strip().upper()
    return {"USB":90, "USB 2.0":90, "HDMI":100, "HDMI TMDS":100, "LVDS":100, "ETHERNET":100}.get(key)


def estimate(model, dk, width, copper, height, mask):
    """K16 单端解析估算。微带 height 为 H，居中带状线为两参考面间距 b，长度单位相同。"""
    dk = positive(dk, "Dk")
    width = positive(width, "W")
    copper = positive(copper, "T")
    height = positive(height, "H")
    effective = 0.8 * width + copper
    if model == "microstrip":
        raw = 87 / math.sqrt(dk + 1.41) * math.log(5.98 * height / effective)
    elif model == "stripline":
        b = height
        raw = 60 / math.sqrt(dk) * math.log(4 * b / (0.67 * math.pi * effective))
    else:
        raise ValueError("未知单端模型")
    corrected = raw - float(number(mask, "阻焊修正"))
    if not math.isfinite(corrected) or corrected <= 0:
        raise ValueError("阻抗估算超出公式适用范围")
    return corrected


def prerequisites(schematic, power):
    erc = schematic.get("erc") or {}
    handoff = schematic.get("handoff") or {}
    origin = "fixture" if schematic.get("data_kind") == "fixture" else "SCH_Drc.check"
    if (schematic.get("review_ready") is not True or schematic.get("issues") or not text_value(schematic.get("fingerprint"))
            or erc.get("origin") != origin or type(erc.get("errors")) is not int or erc["errors"] != 0
            or not isinstance(erc.get("violations"), list)
            or any(not isinstance(v,dict) or v.get("type") != "warn" for v in erc["violations"])
            or ("warnings" in erc and (type(erc["warnings"]) is not int or erc["warnings"]!=len(erc["violations"])))):
        return "等待 M04 放行及本版原理图 ERC 零错误"
    if (not handoff.get("pin_nets") or not handoff.get("process")
            or handoff.get("rigor_level") not in ("L1", "L2", "L3")
            or set(handoff["pin_nets"]) != set(handoff.get("packages", {}))):
        return "缺少逐脚网表或工艺档位，请用当前版本重新生成 M04 交接"
    if handoff.get("next_module") == "M15":
        if (power.get("review_ready") is not True or power.get("fingerprint") != schematic["fingerprint"]
                or power.get("data_kind") != schematic["data_kind"] or power.get("issues")
                or power.get("rigor_level") != handoff["rigor_level"] or not power.get("margins")
                or not isinstance((power.get("handoff") or {}).get("M06"), list)):
            return "等待同版 M15 电源审查放行"
    elif handoff.get("next_module") != "M05":
        return "M04 交接路由不符"
    return None


def check_import(schematic, pcb, issues):
    source = schematic["handoff"]
    sync = pcb["sync"]
    if (sync.get("method") not in ("import_from_schematic", "update_from_schematic")
            or sync.get("ok") is not True or not text_value(sync.get("operation_ref"))
            or not text_value(pcb.get("pcb_uuid")) or sync.get("board") != source["board"]
            or sync.get("schematic_uuid") != source["schematic_uuid"]):
        issues.append("缺少同一板的原理图导入或更新成功记录")
    if sync.get("fingerprint") != schematic["fingerprint"] or sync.get("proposal_id") != source["proposal_id"]:
        issues.append("原理图或选型已变化，需更新到 PCB")
    if sync.get("previous_fingerprint") and sync["previous_fingerprint"] != schematic["fingerprint"]:
        if sync.get("method") != "update_from_schematic":
            issues.append("改版后须走更新到 PCB 流程")
    if sync.get("packages") != source["packages"]:
        issues.append("PCB 位号或封装与原理图不符")
    actual = sync.get("pin_nets", {})
    assigned = {net for pins in actual.values() for net in pins.values() if net is not None}
    missing = {name for name, net in source["networks"].items() if net.get("kind") != "bus"} - assigned
    if missing or assigned - set(source["networks"]):
        issues.append("逐脚网表与网络清单不一致")
    for ref in sorted(set(source["pin_nets"]) | set(actual)):
        expected = source["pin_nets"].get(ref, {})
        found = actual.get(ref, {})
        if not expected or not found:
            issues.append(f"{ref} 位号漏导或多出")
        for pin in sorted(set(expected) | set(found)):
            if pin not in found or pin not in expected or found[pin] != expected[pin]:
                issues.append(f"{ref}.{pin} 导入网表不符")


def check_stack(stack, process, high_speed, issues, flex=None):
    layers, gaps = stack["layers"], stack["gaps_mm"]
    n = len(layers)
    fpc = flex and flex["kind"] == "FPC"
    single = fpc and n == 1 and not high_speed
    if (n < 2 and not single) or n != process["layers"] or len(gaps) != n - 1:
        issues.append("叠层数量与工艺档位或介质层数不符")
        return
    if high_speed and n < 4:
        issues.append("K5 高速条件触发，需多层板")
    copper = [positive(layer["copper_mm"], "成品铜厚") for layer in layers]
    gaps = [positive(g, "介质厚度") for g in gaps]
    if gaps != gaps[::-1] or copper != copper[::-1]:
        issues.append("铜厚或介质厚度不对称")
    outer = positive(flex["outer_dielectric_mm"], "外侧非铜总厚") if fpc else 0
    if not math.isclose(sum(gaps) + sum(copper) + outer, process["thickness_mm"], abs_tol=1e-6):
        issues.append("标称叠层总厚度与工艺板厚不符")
    roles = [layer["role"] for layer in layers]
    if not set(roles) <= {"SIG", "GND", "PWR"} or "SIG" not in roles:
        issues.append("层功能缺失或未知")
    if single:
        if not text_value(flex.get("return_path_ref")):
            issues.append("单面 FPC 缺少回流路径复核")
        return
    for index, layer in enumerate(layers):
        if layer["role"] != "SIG":
            continue
        ref = layer.get("reference")
        if (type(ref) is not int or not 1 <= ref <= n or abs(ref - index - 1) != 1
                or roles[ref-1] not in ("GND", "PWR") or layers[ref-1].get("continuous") is not True):
            issues.append(f"L{index+1} 缺少相邻完整参考面")
        elif layer.get("high_speed") and gaps[min(index, ref-1)] > 0.2:
            issues.append(f"L{index+1} 高速信号参考距离超过 0.2 mm")
        if index and roles[index-1] == "SIG":
            if layer.get("orthogonal") is not True or number(layer.get("spacing_w", 0), "层间间距倍数") < 3:
                issues.append(f"L{index}/L{index+1} 相邻信号层须正交且满足 3W")
    if high_speed and not any(l["role"] == "SIG" and l.get("high_speed") is True for l in layers):
        issues.append("未指定高速信号层")
    if n >= 8 and not any({a, b} == {"PWR", "GND"} for a, b in zip(roles, roles[1:])):
        issues.append("八层及以上缺少相邻电源地对")


def check_rules(pcb, source, issues):
    rules, factory, process = pcb["rules"], pcb["factory"], source["process"]
    if (factory.get("profile") != process["profile"] or factory.get("ref") != process["factory_ref"]
            or not text_value(factory.get("confirmation_ref")) or factory.get("finished_copper") is not True):
        issues.append("缺少匹配的板厂能力、工艺档位或成品铜厚确认")
    if process.get("special") and (not text_value(process.get("confirmation_ref"))
                                   or not text_value(process.get("cost_lead_note"))):
        issues.append("特种工艺缺少单独确认或交期影响说明")
    if rules.get("unit") != "mm" or rules.get("grid_mm") != 0.127:
        issues.append("需统一为毫米并设置 5 mil 栅格")
    if rules.get("short_check") is not True or rules.get("realtime_drc") is not True:
        issues.append("短路检查或实时 DRC 未开启")
    if not text_value(rules.get("realtime_ref")) or not text_value(rules.get("readback_ref")):
        issues.append("缺少当前规则回读或实时 DRC 核验记录")
    defaults = {"trace_mm": 0.1524, "space_mm": 0.1524, "hole_gap_mm": 0.1524,
                "edge_mm": 0.508, "ring_mm": 0.1524}
    for key, initial in defaults.items():
        setting = positive(rules[key], key)
        if setting < positive(factory["min"][key], key):
            issues.append(f"{key} 低于板厂量产下限")
        if setting < initial and not text_value(factory.get("exceptions", {}).get(key)):
            issues.append(f"{key} 低于 K6 起点，需板厂例外依据")
    for key in ("trace_mm", "space_mm"):
        if rules[key] < process[key]:
            issues.append(f"{key} 低于已确认工艺设置")
    classes = rules["classes"]
    if not {"power", "signal"} <= set(classes):
        issues.append("缺少电源或信号网络类")
    for name, net in source["networks"].items():
        group = "power" if net["kind"] in ("power", "ground", "adc_supply") else "signal"
        if name not in classes.get(group, []):
            issues.append(f"{name} 网络类分配不符")
        if net.get("pair") or net["kind"] == "differential":
            if not text_value(rules.get("differential", {}).get(name)):
                issues.append(f"{name} 缺少差分规则")
        if net.get("length_group") and not text_value(rules.get("length", {}).get(net["length_group"])):
            issues.append(f"{name} 缺少等长组规则")
        if net.get("high_voltage") and not text_value(rules.get("K18", {}).get(name)):
            issues.append(f"{name} 缺少 K18 规则确认")
    if Counter(n for group in classes.values() for n in group) != Counter(source["networks"].keys()):
        issues.append("基础网络类存在遗漏、重复或未知网络")
    outline = pcb["outline"]
    if (outline.get("origin") != "bottom_left" or outline.get("locked") is not True
            or outline.get("radius_mm") != 2 or outline.get("stroke_mm") != 0.254):
        issues.append("板框原点、锁定、圆角或线宽不符")
    for key in ("holes", "height", "keepouts", "connectors"):
        if not text_value(outline.get(key)):
            issues.append(f"缺少结构预留记录 {key}")


def check_vias(pcb, source, issues, flex=None):
    vias, rules, factory = pcb["vias"], pcb["rules"], pcb["factory"]
    process = source["process"]
    if flex and flex["kind"] == "FPC" and process["layers"] == 1:
        if vias:
            issues.append("单面 FPC 不应设置跨层过孔")
        return
    if not 1 <= len(vias) <= 3:
        issues.append("过孔规格需为 1 至 3 种")
    special = set(process.get("special", []))
    for via in vias:
        kind = via["kind"]
        if kind not in ("PTH", "blind", "buried", "laser") or kind not in factory["via_types"]:
            issues.append(f"{kind} 板厂未确认该过孔类型")
            continue
        if kind != "PTH" and ("HDI" not in special or source["rigor_level"] == "L1"):
            issues.append("盲埋或激光孔需要确认 HDI 且不适用 L1")
        drill = positive(via["drill_mm"], "钻孔直径")
        pad = positive(via["pad_mm"], "焊盘直径")
        if (pad - drill) / 2 + 1e-10 < rules["ring_mm"]:
            issues.append(f"{kind} 单边环宽不足")
        if drill < positive(factory["min_drill_mm"][kind], "工艺孔径下限"):
            issues.append(f"{kind} 孔径低于板厂下限")
        if kind == "PTH":
            depth = process["thickness_mm"]
            if drill < process["via_drill_mm"]:
                issues.append("通孔孔径低于选型档位")
        else:
            depth = positive(via["depth_mm"], "孔深")
            if depth >= process["thickness_mm"]:
                issues.append("盲埋孔深度必须小于板厚")
        maximum = positive(factory["max_aspect"][kind], "厚径比上限")
        if depth / drill > maximum:
            issues.append(f"{kind} 厚径比超限，孔深/孔径为 {depth/drill:.3f}，板厂上限为 {maximum:g}")
        if kind == "laser" and not 0.1 <= drill <= 0.15:
            issues.append("激光孔需复核 0.1～0.15 mm 初始范围")
        if (kind == "laser" or via.get("in_pad")) and via.get("filled_plated") is not True:
            issues.append("激光孔或盘中孔缺少填孔电镀")
        if via.get("in_pad") and via.get("planarized") is not True:
            issues.append("盘中孔缺少平整化")
    if source["rigor_level"] == "L1" and special.intersection({"HDI", "背钻"}):
        issues.append("L1 不启用 HDI 或背钻")
    if "背钻" in special and positive(pcb["stub_mil"], "背钻残桩") >= 10:
        issues.append("背钻残桩须复核")
    if pcb["timing"]["rate_gbps"] >= 5 and not text_value(pcb.get("backdrill_review")):
        issues.append("5 Gbps 及以上需记录背钻评估")


def impedance(pcb, source, fast, issues):
    stack, rules = pcb["stack"], pcb["rules"]
    networks = source["networks"]
    targets = rules["impedance"]
    controlled = {n for n, net in networks.items()
                  if net.get("controlled") or net.get("pair") or net.get("kind") == "differential"}
    missing = controlled - set(targets)
    if missing or (fast and not targets):
        issues.append("缺少受控网络阻抗规则")
    if targets and not text_value(stack.get("dk_batch_ref")):
        issues.append("需核对特定批次 Dk")
    estimates = {}
    for name, spec in targets.items():
        idx = spec["layer"]
        layers = stack["layers"]
        if name not in networks or type(idx) is not int or not 1 <= idx <= len(layers):
            issues.append(f"{name} 网络或层号无效")
            continue
        layer = layers[idx-1]
        ref = layer.get("reference")
        if (layer["role"] != "SIG" or (fast and layer.get("high_speed") is not True)
                or type(ref) is not int or abs(ref-idx) != 1 or not 1 <= ref <= len(layers)):
            issues.append(f"{name} 未指定有效信号层及参考层")
            continue
        width = positive(spec["width_mm"], "阻抗线宽")
        target = positive(spec["target_ohm"], "目标阻抗")
        tolerance = positive(spec["tolerance_pct"], "阻抗公差")
        if width < rules["trace_mm"] or spec.get("constant_width") is not True:
            issues.append(f"{name} 线宽低于规则或中途变化")
        if tolerance > (7 if fast else 10):
            issues.append(f"{name} 阻抗公差过宽")
        model = spec["model"]
        pair = networks[name].get("pair")
        if networks[name].get("kind") == "differential" and not pair:
            issues.append(f"{name} 差分对未绑定")
            continue
        if pair:
            expected = protocol_ohms(networks[name].get("protocol"))
            if expected and target != expected:
                issues.append(f"{name} 协议差分阻抗目标应为 {expected} Ω")
            if not text_value(spec.get("calculator_ref")) or model != "differential":
                issues.append(f"{name} 差分阻抗须提供含耦合的计算记录")
                continue
            if positive(spec["spacing_mm"], "差分线距") < rules["space_mm"]:
                issues.append(f"{name} 差分间距不足")
            if pair == name or networks.get(pair, {}).get("pair") != name or targets.get(pair) != spec:
                issues.append(f"{name} 差分对参数不一致")
            value = positive(spec["calculated_ohm"], "差分计算值")
            basis = spec["calculator_ref"]
        else:
            if model == "microstrip":
                if idx not in (1, len(layers)) or not text_value(spec.get("mask_ref")):
                    issues.append(f"{name} 微带层位或阻焊修正依据缺失")
                height = stack["gaps_mm"][min(idx, ref)-1]
            elif model == "stripline":
                if (idx in (1, len(layers)) or not text_value(spec.get("height_ref"))
                        or not all(layers[i].get("continuous") and layers[i]["role"] in ("GND","PWR")
                                   for i in (idx-2, idx))):
                    issues.append(f"{name} 带状线缺少两侧完整参考面或 b 定义")
                    continue
                above,below=stack["gaps_mm"][idx-2:idx]
                height=above+below+layer["copper_mm"]
                if not math.isclose(above,below,abs_tol=1e-6):
                    issues.append(f"{name} 非居中带状线需独立场求解记录，不能套用对称公式")
                    continue
                for field in ("plane_spacing_mm","height_mm"):
                    if field in spec and not math.isclose(positive(spec[field],field),height,abs_tol=1e-6):
                        issues.append(f"{name} {field} 与参考面总间距 b={height:g} mm 不符")
            else:
                raise ValueError("单端仅支持 microstrip / stripline")
            value = estimate(model, layer["dk"], width, layer["copper_mm"], height, spec["mask_ohm"])
            basis = "K16 解析估算" if model=="microstrip" else f"K16 居中带状线解析估算 b={height:g} mm"
        deviation = (value / target - 1) * 100
        estimates[name] = {"basis": basis, "ohm": round(value, 4), "target_ohm": target,
                           "deviation_pct": round(deviation, 4), "tolerance_pct": tolerance}
        if abs(deviation) > tolerance + 1e-9:
            issues.append(f"{name} 阻抗超出指定公差")
    return estimates


def assess(schematic, pcb, power=None, snapshot=None):
    kind = schematic["data_kind"]
    if kind not in ("fixture", "project") or kind != pcb["data_kind"]:
        raise ValueError("工程与样例不可混用")
    blocked = prerequisites(schematic, power or {})
    if blocked:
        return {"data_kind": kind, "review_ready": False, "issues": [blocked], "handoff": None}
    source = schematic["handoff"]
    issues = []
    if kind == "project" and (not snapshot or pcb.get("readback_sha256") != snapshot["sha256"]):
        issues.append("原生 PCB 回读缺失或指纹变化，须复核导入网表、叠层和规则")
    if source.get("S11"):
        from s11_rules import verify
        verify(schematic, pcb["pcb_uuid"], pcb.get("s11"), snapshot)
    check_import(schematic, pcb, issues)
    if source.get("S12") and pcb["sync"]["method"] != "update_from_schematic":
        issues.append("S12 变体须从同源原理图更新 PCB")
    from s3 import plan
    s3 = plan(source, pcb)
    from s4 import plan as plan_interfaces
    s4 = plan_interfaces(source, pcb)
    from s5 import plan as plan_flex
    s5 = plan_flex(source, pcb)
    from s6 import plan as plan_topics
    s6 = (plan_topics(source, pcb, s4, s5)
          if kind == "project" or "applications" in source or "s6" in pcb else {})
    timing = pcb["timing"]
    frequency = number(timing["max_mhz"], "最高频率")
    rise = positive(timing["rise_ns"], "最快上升时间")
    rate = number(timing["rate_gbps"], "最高数据率")
    fast = bool(s4) or frequency >= 5 or rise < 5 or rate >= 5 or timing.get("high_speed") is True
    check_stack(pcb["stack"], source["process"], fast, issues, s5)
    check_rules(pcb, source, issues)
    check_vias(pcb, source, issues, s5)
    estimates = impedance(pcb, source, fast, issues)
    if source.get("S11"):
        from s11 import board_limits
        library_limits = board_limits(source, estimates)
    handoff = None
    if not issues:
        handoff = {
            **({"S11": pcb["s11"]} if source.get("S11") else {}),
            "M06": {"board": source["board"], "stack": pcb["stack"], "outline": pcb["outline"],
                    **({"S12": source["S12"]} if source.get("S12") else {}),
                    **({"S13": source["S13"]} if source.get("S13") else {}),
                    **({"S11": library_limits} if source.get("S11") else {}),
                    "pcb_uuid": pcb["pcb_uuid"], "rigor_level": source["rigor_level"],
                    "pin_nets": source["pin_nets"], "networks": source["networks"],
                    "timing": pcb["timing"], "power_review": power if source["next_module"] == "M15" else None,
                    "placement_rules": source["placement_rules"], "packages": source["packages"]},
            "M07": {**({"S11": library_limits} if source.get("S11") else {}),
                    **({"S3": s3} if s3 else {}), **({"S4": s4} if s4 else {}),
                    **({"S5": s5} if s5 else {}),
                    **({"S6": s6} if s6 else {}),
                    "rules": pcb["rules"], "vias": pcb["vias"], "impedance": estimates,
                    "process": source["process"], "factory": pcb["factory"]},
        }
    return {"data_kind": kind, "review_ready": not issues, "issues": issues,
            "fingerprint": schematic["fingerprint"], "high_speed": fast,
            "impedance": estimates, "handoff": handoff}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pcb", type=Path, nargs="?", help="PCB 前置检查记录")
    parser.add_argument("--example", type=Path, metavar="M04", help="离线 M04 样例交接文件")
    parser.add_argument("--session", help="本任务的活动 CLI 会话 ID")
    parser.add_argument("--client", default="lceda-pro")
    parser.add_argument("--snapshot", action="store_true", help="读取原生数据与指纹，供整理检查记录")
    from workflow import arguments, record as record_stage
    args = arguments(parser)
    state = read_json(ROOT / ".eda-master/state.json")
    power = {}
    snapshot = None
    if args.example:
        if args.session or args.snapshot:
            parser.error("离线案例不使用工程会话")
        schematic = read_json(args.example)
        if schematic["data_kind"] != "fixture":
            raise ValueError("样例交接必须为 fixture")
    else:
        schematic = state["schematic"]
        power = state.get("power_review", {})
        blocked = prerequisites(schematic, power)
        if blocked:
            print(json.dumps({"stage": blocked, "review_ready": False, "handoff": None}, ensure_ascii=False))
            return 2 if args.pcb or args.snapshot else 0
        if (schematic["data_kind"] != "project"
                or schematic["handoff"]["proposal_id"] != state["selection"]["confirmed_id"]
                or schematic["handoff"]["rigor_level"] != state["rigor_level"]):
            raise ValueError("M04 交接与当前项目不匹配")
    if not args.pcb:
        parser.error("需要 PCB 前置检查记录")
    pcb = read_json(args.pcb)
    if pcb["data_kind"] != schematic["data_kind"]:
        raise ValueError("样例与工程数据类别不一致")
    if not args.example:
        if not args.session:
            parser.error("需要指定工程会话 --session")
        snapshot = readback(args.client, args.session, pcb["pcb_uuid"])
        if args.snapshot:
            print(json.dumps(snapshot, ensure_ascii=False, indent=2))
            return 0
    if not args.example:
        from s1 import guard
        guard(state, 5, pcb)
    result = assess(schematic, pcb, power, snapshot)
    if not args.example and result["review_ready"]:
        from s2 import triggers
        reasons = triggers(dict(state, pcb_preflight=result))
        if reasons:
            result["S2_before_layout"] = reasons
    if args.record_state:
        record_stage(ROOT, state, 5, result)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if result["review_ready"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError,
            IndexError, subprocess.SubprocessError) as exc:
        print(f"M05 输入或接口异常：{exc}", file=sys.stderr)
        sys.exit(1)
