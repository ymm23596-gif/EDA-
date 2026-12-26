"""在栅格整理前后复核目标线段、真实引脚和相邻连接。无编辑器写入。"""

from collections import Counter, defaultdict

from native_checks import number, require
from sheet_move_review import sheet


def edge(x, y, X, Y):
    for v in (x, y, X, Y):
        number(v, "端点")
    require((x == X) != (y == Y), "目标线不是非零正交线段")
    return tuple(sorted(((x, y), (X, Y))))


def wires(rows, targets):
    data = defaultdict(Counter)
    for kind, r in rows.values():
        if kind == "LINE" and r.get("lineGroup") in targets:
            data[r["lineGroup"]][
                edge(r["startX"], -r["startY"], r["endX"], -r["endY"])
            ] += 1
    return data


def pin_table(items):
    pins = {}
    for owner, entries in items.items():
        for num, label, x, y, nc in entries:
            key = (owner, num)
            require(num and key not in pins, "缺少或重复脚号")
            pins[key] = (
                label,
                round(number(x, "引脚"), 6),
                round(number(y, "引脚"), 6),
                nc,
            )
    return pins


def contacts(lines, pins):
    result = defaultdict(set)
    for wire, segments in lines.items():
        for (x, y), (X, Y) in segments:
            for pin, (_, px, py, _) in pins.items():
                if x <= px <= X and y <= py <= Y:
                    result[pin].add(wire)
    return result


def audit(before, after, pins_old, pins_new, plan, *, max_step=2):
    uid, old = sheet(before)
    uid2, new = sheet(after)
    require(uid == uid2 and plan, "图页或计划缺失")
    require(number(max_step, "位移上限") > 0, "无效位移上限")
    parts = {k for k in plan if old[k][0] == "COMPONENT"}
    wire_ids = plan.keys() - parts
    require(wire_ids and all(old[i][0] == "WIRE" for i in wire_ids), "需要导线")
    start = wires(old, wire_ids)
    end = wires(new, wire_ids)
    a = pin_table(pins_old)
    b = pin_table(pins_new)
    require(a and a.keys() == b.keys() and parts <= pins_old.keys(), "引脚清单不完整")
    for i in plan:
        require(new[i][0] == old[i][0], "对象类型改变")
    moves = {}
    for i in parts:
        r = old[i][1]
        s = new[i][1]
        require([s["x"], -s["y"]] == plan[i], "器件落点不符")
        require(
            all(r.get(k) == s.get(k) for k in ["partId", "rotation", "isMirror"]),
            "器件属性改变",
        )
        moves[i] = (s["x"] - r["x"], r["y"] - s["y"])
        require(max(map(abs, moves[i])) <= max_step, "器件位移超限")
    for pin, (label, x, y, nc) in a.items():
        dx, dy = moves.get(pin[0], (0, 0))
        require((label, x + dx, y + dy, nc) == b[pin], "引脚位置、名称或 NC 状态改变")
    for i in wire_ids:
        require(
            start[i] and end[i] == Counter(edge(*line) for line in plan[i]),
            "线段与预期不符",
        )
        require(start[i].total() == end[i].total(), "分支数改变")
        # 同网节点不可合并或拆开，移动前后必须能按轴向及端点一一对应。
        remap = {}
        for segment in start[i].elements():
            matches = []
            for dest in end[i]:
                if (segment[0][0] == segment[1][0]) != (dest[0][0] == dest[1][0]):
                    continue
                if all(
                    abs(v - w) <= max_step
                    for p, q in zip(segment, dest)
                    for v, w in zip(p, q)
                ):
                    matches.append(dest)
            require(
                len(matches) == 1 and end[i][matches[0]] == start[i][segment],
                "导线对应不唯一",
            )
            for p, q in zip(segment, matches[0]):
                require(remap.setdefault(p, q) == q, "分支拆开")
        require(len(set(remap.values())) == len(remap), "节点合并")
    first = contacts(start, a)
    last = contacts(end, b)
    require(first and first == last, "引脚接触的导线改变")
    require(wire_ids == set().union(*last.values()), "存在未经引脚核对的导线")
    require(all(any(pin[0] == i for pin in last) for i in parts), "器件缺接触证据")
    return {
        "page": uid,
        "parts": len(parts),
        "wires": len(wire_ids),
        "segments": sum(s.total() for s in end.values()),
        "attached": len(last),
        "observed_pins": len(b),
    }
