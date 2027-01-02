"""按网络、铜层、实际相接的线段检查走线方向。输入单位同一即可。"""

from collections import defaultdict
from math import atan2, degrees, radians, isfinite
from cmath import exp


def defects(net, lines, arcs=(), tolerance=1e-7, terminals=()):
    """行格式为层号、两端 xy 和宽度。弧线另含有符号圆心角（度）。

    只在同一层、同一网络的双向连续节点检查转角。三通和分支不冒充转角。
    相邻共线段先合并方向，避免分割线段或颠倒画线方向掩盖连续台阶。
    """
    ends = defaultdict(list)
    faults = []

    def flag(kind, key):
        layer, x, y = key
        faults.append(dict(net=net, layer=layer, x=x, y=y, problem=kind))

    def edge(row, curve):
        layer, x, y, u, v, width, *tail = row
        a = (layer, x, y)
        b = (layer, u, v)
        z = complex(u - x, v - y)
        if not all(map(isfinite, (x, y, u, v, width))) or abs(z) <= tolerance:
            flag("无效线段", a)
            return
        d = z / abs(z)
        if curve:
            angle = tail[0]
            if not isfinite(angle) or not 0 < abs(angle) < 360:
                flag("无效圆弧", a)
                return
            half = exp(0.5j * radians(angle))
            start, end = d / half, -d * half
        else:
            dx, dy = abs(z.real), abs(z.imag)
            if min(dx, dy, abs(dx - dy)) > tolerance:
                flag("非水平、垂直或 45°", a)
            start, end = d, -d
        ends[a].append((b, start, curve))
        ends[b].append((a, end, curve))

    for row in lines:
        edge(row, False)
    for row in arcs:
        edge(row, True)
    for node, links in ends.items():
        if len(links) != 2:
            continue
        (p, a, arc1), (q, b, arc2) = links
        dot = (a * b.conjugate()).real
        if arc1 or arc2:
            if abs(a + b) > 1e-4:
                flag("圆弧连接不相切", node)
        elif dot >= -1e-7:
            flag("直角、锐角或折返", node)
    # 两个方向来回交替，至少五段，即连续四次反向折弯。
    # 从所有非二度节点出发，端点相反或列表乱序不影响结果。
    stops = set(terminals)
    seen = set()

    def interior(node):
        return (
            len(ends[node]) == 2
            and node not in stops
            and not any(t[2] for t in ends[node])
        )

    for head in sorted(ends, key=interior):
        for target, _, curve in ends[head]:
            if curve or (head, target) in seen:
                continue
            p, q = head, target
            history = []
            reported = False
            while (p, q) not in seen:
                seen.update(((p, q), (q, p)))
                direction = round(degrees(atan2(q[2] - p[2], q[1] - p[1])) / 45) % 8
                if not history or history[-1][0] != direction:
                    history.append((direction, p))
                    history = history[-5:]
                    if len(history) == 5:
                        a, b, c, d, e = [s[0] for s in history]
                        if a == c == e and b == d and (a - b) % 8 in (1, 7):
                            if not reported:
                                flag("连续台阶", history[1][1])
                            reported = True
                        else:
                            reported = False
                if len(ends[q]) != 2 or q in stops:
                    break
                nxt = [s for s in ends[q] if s[0] != p]
                if not nxt or nxt[0][2]:
                    break
                p, q = q, nxt[0][0]
    return faults


def inspect_routes(routes, pads):
    """专业版官方接口读回，单位 mil。仅台阶判定分隔实际过孔、焊盘，角度检查不豁免。"""
    result = []
    centers = defaultdict(list)
    for group in pads.values():
        for _, net, x, y, _, _, layer in group:
            if net:
                centers[net].append((layer, x, y))
    for net, obj in routes.items():
        stops = set()
        contacts = centers[net] + [(12, x, y) for x, y, *_ in obj.get("vias", ())]
        lines = []
        for layer, x, y, u, v, w in obj.get("lines", ()):
            # 保存时专业版可能合并穿过焊盘中心的共线段。在投影点虚拟分段，
            # 不改画布；50 μm 栅格的半对角线约 1.4 mil，与方向容差独立。
            start = complex(x, y)
            vector = complex(u - x, v - y)
            cuts = {0: (x, y), 1: (u, v)}
            for l, i, j in contacts:
                if l not in (12, layer) or not vector:
                    continue
                point = complex(i, j)
                t = min(1, max(0, ((point - start) / vector).real))
                if abs(point - (start + t * vector)) > 1.4:
                    continue
                if abs(point - start) <= 1.4:
                    t = 0
                elif abs(point - complex(u, v)) <= 1.4:
                    t = 1
                hit = start + t * vector
                cuts.setdefault(t, (hit.real, hit.imag))
                stops.add((layer, *cuts[t]))
            a = (x, y)
            for t in sorted(cuts)[1:]:
                b = cuts[t]
                lines.append((layer, *a, *b, w))
                a = b
        result.extend(
            defects(net, lines, obj.get("arcs", ()), tolerance=0.00051, terminals=stops)
        )
    return result
