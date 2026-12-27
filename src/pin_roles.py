"""按手册指定的供电方式核对引脚、焊盘与两份网表。只读，禁止从引脚名推断电压。"""

from collections import defaultdict

from assembly_review import devices
from m18_facts import net_map
from native_checks import name, require


def _rows(value, label):
    require(
        isinstance(value, list) and value and all(isinstance(i, dict) for i in value),
        f"{label}不能为空或缺行",
    )
    return value


def _identity(sides, ref):
    one, two = (d.get(ref, {}) for d in sides)
    for field in (
        "Unique ID",
        "FOOTPRINT",
        "Manufacturer Part",
        "Convert to PCB",
        "Add into BOM",
    ):
        require(
            name(one.get(field), field) == two.get(field), f"{ref} 双端 {field} 不一致"
        )
    require(
        one["Convert to PCB"] == one["Add into BOM"] == "yes", f"{ref} 未装配或未转 PCB"
    )
    return one


def _capture(item, data):
    require(
        isinstance(data, dict) and data.get("uid") == item["Unique ID"],
        "回读对象缺失或身份错误",
    )
    symbols, lands = {}, defaultdict(list)
    for pin in _rows(data.get("pins"), "引脚"):
        n = name(pin.get("pinNumber"), "引脚号")
        require(
            n not in symbols and type(pin.get("noConnected")) is bool,
            "重复引脚或 NC 标记无效",
        )
        symbols[n] = pin
    seen = set()
    for pad in _rows(data.get("pads"), "焊盘"):
        n = name(pad.get("number"), "焊盘号")
        key = name(pad.get("id"), "焊盘 ID")
        net = pad.get("net")
        require(
            key not in seen and isinstance(net, str) and net == net.strip(),
            "重复焊盘或焊盘网络缺失",
        )
        seen.add(key)
        lands[n].append(net)
    return symbols, lands


def audit_pin_roles(schematic, pcb, captures, rules):
    """逐脚声明特定模式下的目标网络及对端，或手册明确要求的空脚。结论只涵盖规则内端点。"""
    require(isinstance(captures, dict), "缺少回读数据")
    sides = devices(schematic), devices(pcb)
    maps = [net_map(s, strict=True) for s in (schematic, pcb)]
    used = set()
    rows = []
    for rule in _rows(rules, "规则"):
        ref = name(rule.get("ref"), "位号")
        require(ref not in used, "不得为同一器件混用多种供电模式")
        used.add(ref)
        source = name(rule.get("source"), "手册及页码")
        mode = name(rule.get("mode"), "工作模式")
        item = _identity(sides, ref)
        require(
            item["Manufacturer Part"] == rule.get("mpn")
            and item["FOOTPRINT"] == rule.get("footprint"),
            "型号或封装与手册规则不匹配",
        )
        symbols, lands = _capture(item, captures.get(ref))
        checked = set()
        for pin in _rows(rule.get("pins"), "端点约束"):
            n = name(pin.get("number"), "脚号")
            label = name(pin.get("name"), "引脚名")
            require(
                n not in checked and n in symbols and n in lands,
                "约束重复或引脚、焊盘回读不完整",
            )
            checked.add(n)
            require(symbols[n].get("pinName") == label, "引脚名与手册规则不一致")
            marker = symbols[n]["noConnected"]
            a, b = (m.get(ref, {}).get(n, "") for m in maps)
            errors = []
            if a != b:
                errors.append("网表不一致")
            if any(v != b for v in lands[n]):
                errors.append("焊盘与 PCB 网表不一致")
            anchor = None
            if pin.get("role") == "isolated":
                require("net" not in pin and "anchor" not in pin, "隔离脚约束冲突")
                net = ""
                if a or b or any(lands[n]):
                    errors.append("应悬空的脚有连接")
                if not marker:
                    errors.append("缺少 NC 标记")
            else:
                require(pin.get("role") == "supply", "未知引脚约束")
                net = name(pin.get("net"), "目标网络")
                anchor = pin.get("anchor")
                require(
                    isinstance(anchor, list) and len(anchor) == 2, "缺少对端位号与脚号"
                )
                other, number = (name(x, "对端") for x in anchor)
                require(other != ref, "电源对端不能取器件自身")
                _identity(sides, other)
                if not all(m.get(other, {}).get(number) == net for m in maps):
                    errors.append("对端不在目标网络")
                if marker:
                    errors.append("供电脚标为 NC")
                if not a or not b or not all(lands[n]):
                    errors.append("供电脚缺少连接")
                if any(v and v != net for v in (a, b, *lands[n])):
                    errors.append("供电脚网络错误")
            rows.append(
                {
                    "ref": ref,
                    "pin": n,
                    "name": label,
                    "mode": mode,
                    "source": source,
                    "expected": net,
                    "anchor": anchor,
                    "schematic": a,
                    "pcb": b,
                    "pads": lands[n],
                    "noConnected": marker,
                    "issues": errors,
                }
            )
    return {
        "checked": len(rows),
        "pending": sum(bool(x["issues"]) for x in rows),
        "rows": rows,
        "release": False,
    }
