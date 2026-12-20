"""M04 画法询问和逐脚接线计划。只输出本工程的设计决策，不调用编辑器。"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import interactions as qa
from controller import read_json

QUESTION = "原理图采用哪种画法？"
STYLES = ("标签画法", "传统画法", "标签画法+传统画法", "随便", "其它")
DESCRIPTIONS = (
    "每个已连接引脚以短线接同名网络标签，沿用两套 STM32 参考板的画法。",
    "器件之间实线连接，电源和地用符号，参数就近显示，跨页用端口。",
    "两脚元件优先实接，多脚芯片使用标签，其余接线结合项目规则判断。",
    qa.WARNING,
    "请说明要实接、用标签或使用电源与地符号的器件和网络。",
)
MODES = ("标签", "实线", "电源符号", "接地符号")
RULES = ("pins", "nets", "refs")


def question():
    return {
        "question": QUESTION,
        "options": list(STYLES),
        "descriptions": list(DESCRIPTIONS),
        "warning": qa.WARNING,
    }


def components(drawing):
    if "pages" in drawing:
        for idx, page in enumerate(drawing["pages"]):
            for item in page["components"]:
                yield (
                    item["ref"],
                    idx,
                    {k: p.get("net") for k, p in item["pins"].items()},
                )
    else:
        parts = drawing["parts"]
        for item in parts.values() if isinstance(parts, dict) else parts:
            yield item["ref"], item.get("page", 0), item["nets"]


def normalize(reply):
    if isinstance(reply, str):
        reply = reply.strip()
        if qa.delegated(reply):
            return "随便"
        if reply in STYLES:
            return reply
        for i, c in enumerate("ABCDE"):
            if reply.upper() in (c, str(i + 1)):
                return STYLES[i]
    raise ValueError("请先选择原理图画法，未选择不会动笔")


def supply(net, meta):
    kind = meta.get("kind")
    if kind == "ground" or (
        not kind and net in ("GND", "AGND", "DGND", "PGND", "PE", "VSS")
    ):
        return {"AGND": "AnalogGround", "PE": "ProtectGround"}.get(net, "Ground")
    if kind in ("power", "adc_supply") or (
        not kind
        and net
        in (
            "VCC",
            "VDD",
            "VDDA",
            "AVDD",
            "VBUS",
            "VBAT",
            "3V3",
            "+3V3",
            "5V",
            "+5V",
            "12V",
            "+12V",
        )
    ):
        return "Power"


def plan(drawing, choice, rules=None, *, announce=True):
    answer = normalize(choice)
    parts = list(components(drawing))
    if not parts or len({r for r, _, _ in parts}) != len(parts):
        raise ValueError("位号为空或重复")
    if rules is None:
        rules = drawing.get("wiring_rules", {})
    elif "wiring_rules" in drawing and rules != drawing["wiring_rules"]:
        raise ValueError("接线计划与本工程指定的规则不一致")
    if not isinstance(rules, dict) or set(rules) - {"description", "base", *RULES}:
        raise ValueError("未识别的接线规则字段")
    if answer == "其它":
        if not str(rules.get("description") or "").strip() or not (
            rules.get("base") or any(rules.get(k) for k in RULES)
        ):
            raise ValueError("其它画法需要用户说明及对应接线规则，不能自行猜测")
    elif "base" in rules:
        raise ValueError("只有其它画法可以指定基础画法")
    if answer in STYLES[:2] and rules:
        raise ValueError("如需局部改写，请选择混合画法或其它")
    if answer == "随便":
        dense = any(len(p) > 2 for _, _, p in parts)
        base = STYLES[2] if dense else STYLES[1]
        reason = (
            "多脚器件用标签减少长线，两脚支路就近实接"
            if dense
            else "只有简单器件，沿导线即可追踪支路"
        )
        if announce:
            qa.resolve(None if qa.mode.active() else answer, base, reason)
    else:
        base = rules.get("base", STYLES[2]) if answer == "其它" else answer
        reason = rules.get("description") or "按用户选择"
    if base not in STYLES[:3]:
        raise ValueError("基础画法须是前三种之一")
    for key in RULES:
        if not isinstance(rules.get(key, {}), dict) or any(
            v not in MODES for v in rules.get(key, {}).values()
        ):
            raise ValueError("接线规则需明确指定标签、实线、电源符号或接地符号")
    pages = defaultdict(set)
    for ref, index, pins in parts:
        for net in pins.values():
            if net:
                pages[net].add(index)
    used = defaultdict(set)
    result = {}
    for ref, index, pins in parts:
        row = result[ref] = {}
        for num, net in pins.items():
            if net is None:
                row[num] = {"net": None, "mode": "NC"}
                continue
            if not isinstance(net, str) or not net.strip():
                raise ValueError("空网名不能代替 NC")
            flag = supply(net, drawing.get("nets", {}).get(net, {}))
            mode = (
                "标签"
                if base == STYLES[0] or (base == STYLES[2] and len(pins) > 2)
                else "实线"
            )
            if mode == "实线" and flag:
                mode = "电源符号" if flag == "Power" else "接地符号"
            for k, key in (("pins", ref + "." + num), ("nets", net), ("refs", ref)):
                if key in rules.get(k, {}):
                    used[k].add(key)
                    mode = rules[k][key]
                    break
            if mode in MODES[2:] and (
                not flag or (mode == "电源符号") != (flag == "Power")
            ):
                raise ValueError(f"{ref}.{num} 电源或地符号与网络定义不符")
            row[num] = {"net": net, "mode": mode, "cross": len(pages[net]) > 1}
            if mode in MODES[2:]:
                row[num]["flag"] = flag
    for k in RULES:
        unknown = rules.get(k, {}).keys() - used[k]
        if unknown:
            raise ValueError(
                "接线规则未命中有效引脚或被完全覆盖 " + ",".join(sorted(unknown))
            )
    return {
        "choice": answer,
        "style": base,
        "reason": reason,
        "rules": rules,
        "pins": result,
        "warning": qa.WARNING if answer == "随便" else None,
    }


def verify_page(page, wiring, issues, touches):
    """只在导线端点、引脚或标记处合并同网导线，不把无节点交叉当作连接。"""
    wires, markers, pins = defaultdict(list), defaultdict(list), defaultdict(list)
    for w in page["wires"]:
        wires[w["net"]].extend(zip(w["points"], w["points"][1:]))
    for m in page["labels"]:
        pt = m.get("anchor") or (m["box"][0], m["box"][3])
        markers[m["net"]].append((tuple(pt), m.get("kind", "label")))
    for item in page["components"]:
        ref = item["ref"]
        if wiring["style"] != STYLES[0] and item.get("parameter_visible") is not True:
            issues.append(f"{ref} 缺少参数可见记录")
        for num, p in item["pins"].items():
            spec = wiring["pins"][ref][num]
            if spec["mode"] != "NC":
                pins[spec["net"]].append((tuple(p["point"]), ref + "." + num, spec))
    for net, group in pins.items():
        nodes = {p for p, _, _ in group} | {p for p, _ in markers[net]}
        for a, b in wires[net]:
            nodes.update((tuple(a), tuple(b)))
        parent = {p: p for p in nodes}

        def root(p, parent=parent):
            while p != parent[p]:
                parent[p] = parent[parent[p]]
                p = parent[p]
            return p

        for a, b in wires[net]:
            for pt in nodes:
                if touches(pt, a, b):
                    parent[root(pt)] = root(tuple(a))
        ends = defaultdict(set)
        for p, kind in markers[net]:
            ends[root(p)].add(kind)
        real = set()
        labels = any(spec["mode"] == "标签" for _, _, spec in group)
        for p, name, spec in group:
            branch = root(p)
            if spec["mode"] == "标签":
                if (
                    "label" not in ends[branch]
                    or sum(root(pt) == branch for pt, _, _ in group) != 1
                ):
                    issues.append(f"{name} 缺少独立同名标签")
            elif spec["mode"] == "实线":
                real.add(branch)
                if spec["cross"] and "port" not in ends[branch]:
                    issues.append(f"{name} 缺少跨页端口")
                if labels and not spec["cross"] and "label" not in ends[branch]:
                    issues.append(f"{name} 实接支路缺少同名标签")
                if len(group) == 1 and not spec["cross"]:
                    issues.append(f"{name} 无实接对端")
            elif spec["flag"] not in ends[branch]:
                issues.append(f"{name} 缺少{spec['mode']}")
        if len(real) > 1:
            issues.append(f"{net} 应实接的器件之间导线不连续")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design", type=Path, nargs="?")
    parser.add_argument("--answer", help="画法原词、A 至 E 或 1 至 5")
    parser.add_argument("--rules", type=Path, help="用户说明和项目接线规则 JSON")
    args = parser.parse_args()
    if not args.design:
        print(json.dumps(question(), ensure_ascii=False, indent=2))
        return
    drawing = read_json(args.design)
    choice = args.answer
    if choice in qa.mode.ON:
        qa.mode.switch("on")
        choice=None
    if choice is None and qa.mode.active():
        choice="随便"
    if choice is None and sys.stdin.isatty():
        print(QUESTION, file=sys.stderr)
        for i, (style, detail) in enumerate(zip(STYLES, DESCRIPTIONS), 1):
            print(i, style, detail, file=sys.stderr)
        choice = input()
        if choice in qa.mode.ON:
            qa.mode.switch("on")
            choice="随便"
    if choice is None:
        print(json.dumps(question(), ensure_ascii=False))
        raise SystemExit(2)
    rules = read_json(args.rules) if args.rules else drawing.get("wiring_rules")
    if normalize(choice) == "其它" and not rules and sys.stdin.isatty():
        print("请说明怎么接线。若改选随便，" + qa.WARNING, file=sys.stderr)
        description = input().strip()
        if qa.delegated(description):
            choice = "随便"
        else:
            print(
                "请填写接线规则 JSON，或由对话助手根据说明整理。可改选随便，" + qa.WARNING,
                file=sys.stderr,
            )
            from controller import loads

            reply = input().strip()
            if qa.delegated(reply):
                choice = "随便"
            else:
                rules = dict(loads(reply), description=description)
    print(json.dumps(plan(drawing, choice, rules), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, EOFError) as error:
        print(f"M04 暂停，{error}", file=sys.stderr)
        raise SystemExit(2)
