"""跨板线束逐脚核对。"""

from engineering import exact, fields, ident, interval, outcome, require, seq


def check(data):
    fields(data, "left right wires")
    ports = {}
    for end in ("left", "right"):
        items = data[end]
        require(isinstance(items, dict) and 0 < len(items) <= 512, "连接器针位缺失")
        ports[end] = {}
        for pin, spec in items.items():
            fields(spec, "signal role volts", "logic_v")
            role = spec["role"]
            require(role in ("source", "sink", "ground"), "方向未知")
            bounds = interval(spec["volts"], -1e15)
            require(role != "ground" or bounds == (0, 0), "地参考不为零")
            logic = None
            if "logic_v" in spec:
                logic = interval(spec["logic_v"], -1e15)
                require(
                    role != "ground" and bounds[0] <= logic[0] < logic[1] <= bounds[1],
                    "逻辑阈值与电压范围不符 " + pin,
                )
            ports[end][ident(pin)] = (ident(spec["signal"]), role, bounds, logic)
    seen = {"left": set(), "right": set()}
    issues = []
    paths = []
    margins = []
    for wire in seq(data["wires"]):
        a, b = seq(wire, 2)
        line = ident(a) + " → " + ident(b)
        for end, pin in (("left", a), ("right", b)):
            require(pin in ports[end], "线束引用未知针位")
            if pin in seen[end]:
                issues.append(line + " 重复占用 " + pin)
            seen[end].add(pin)
        x, y = ports["left"][a], ports["right"][b]
        if x[0] != y[0]:
            issues.append(line + " 信号不符 " + x[0] + "/" + y[0])
        if x[1] == "sink":
            x, y = y, x
        if (x[1], y[1]) == ("source", "sink"):
            if x[3] is not None and y[3] is not None:
                low = exact(y[3][0]) - exact(x[3][0])
                high = exact(x[3][1]) - exact(y[3][1])
                margins.append(
                    {"pins": [a, b], "low_v": float(low), "high_v": float(high)}
                )
                if low < 0 or high < 0:
                    issues.append(line + " 逻辑电平不兼容")
            elif x[3] is not None or y[3] is not None:
                issues.append(line + " 两端逻辑阈值不完整")
            if x[2][0] < y[2][0] or x[2][1] > y[2][1]:
                issues.append(line + " 超出接收范围")
        elif x[1] != "ground" or y[1] != "ground":
            issues.append(line + " 驱动方向冲突")
        paths.append(line)
    for end, occupied in seen.items():
        issues.extend(end + " 漏接 " + p for p in sorted(ports[end].keys() - occupied))
    return outcome(
        {"connections": paths, "logic_margins": margins, "logic_checked": len(margins)},
        issues,
    )
