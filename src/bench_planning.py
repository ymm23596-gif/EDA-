"""总线、存储、矩形装配和测试计划的只读工具。"""

import math
from itertools import combinations

from bench_tables import numbers, table
from engineering import exact, fields, ident, integer, num, require, unique


def records(obj, limit=256):
    require(
        isinstance(obj, dict) and 0 < len(obj) <= limit,
        "记录数须在 1 到 " + str(limit) + " 之间",
    )
    return [(ident(k), v) for k, v in obj.items()]


def bus(d):
    fields(d, "bitrate_bps window_us max_pct messages")
    speed = integer(d["bitrate_bps"], 1, 10**12)
    window = integer(d["window_us"], 1, 10**12)
    share = exact(num(d["max_pct"], 0, 100)) / 100
    rates = []
    bursts = []
    load = 0
    demand = 0
    for name, m in records(d["messages"]):
        fields(m, "payload_bytes overhead_bits period_us retries gap_us")
        bits = 8 * integer(m["payload_bytes"], 0, 10**7) + integer(
            m["overhead_bits"], 0, 10**8
        )
        require(bits > 0, "报文总位数必须为正")
        period = integer(m["period_us"], 1, 10**12)
        tries = 1 + integer(m["retries"], 0, 100)
        gap = integer(m["gap_us"], 0, 10**9)
        base = exact(bits) * 1000000 / speed + gap
        cost = base * tries
        count = (window + period - 1) // period
        rates.append([name, bits, float(base), float(cost), float(100 * cost / period)])
        bursts.append([name, count, count * tries, float(cost * count)])
        load += cost / period
        demand += cost * count
    return {
        "frames": table(
            "每次尝试含声明的间隔，按最大重试次数计",
            "消息 每帧位数 单次μs 每周期μs 占用%",
            rates,
        ),
        "burst": table(
            "窗口起点同步释放，右端点不计入", "消息 释放数 发送次数 需求μs", bursts
        ),
        "budget": table(
            "串行总线负载估算，不证明单帧截止时间",
            "项目 需求μs 配额μs 余量μs 判定",
            [
                [
                    k,
                    float(v),
                    float(window * share),
                    float(window * share - v),
                    "负载超限" if v > window * share else "未超出",
                ]
                for k, v in [("平均折算", load * window), ("窗口突发", demand)]
            ],
        ),
    }


def flash(d):
    fields(d, "capacity_b erase_b partitions")
    size = integer(d["capacity_b"], 1, 2**48)
    block = integer(d["erase_b"], 1, size)
    ranges = []
    layout = []
    for name, p in records(d["partitions"]):
        fields(p, "offset_b length_b")
        start = integer(p["offset_b"], 0, 2**48)
        end = start + integer(p["length_b"], 1, 2**48)
        ranges.append((start, end, name))
    cursor = 0
    gaps = []
    for start, end, name in sorted(ranges):
        faults = []
        if end > size:
            faults.append("越界")
        if start % block or end % block:
            faults.append("未对齐")
        if cursor < min(start, size):
            gaps.append([cursor, min(start, size), min(start, size) - cursor])
        cursor = max(cursor, min(end, size))
        layout.append(
            [
                name,
                start,
                end,
                hex(start),
                hex(end - 1),
                "、".join(faults) or "范围内且对齐",
            ]
        )
    if cursor < size:
        gaps.append([cursor, size, size - cursor])
    conflict = []
    for (a, b, x), (c, e, y) in combinations(sorted(ranges), 2):
        common = max(0, min(b, e) - c)
        shared = max(0, (min(b, e) + block - 1) // block - c // block)
        if shared:
            conflict.append(
                [x, y, common, shared, "字节重叠" if common else "共享擦除块"]
            )
    return {
        "layout": table(
            "地址相对存储区起点，区间左闭右开",
            "分区 起始B 结束不含B 首地址 末地址 状态",
            layout,
        ),
        "conflicts": table(
            "按声明区间比对字节与擦除块", "分区一 分区二 重叠B 共用块数 风险", conflict
        ),
        "gaps": table(
            "按区内已占字节并集求空洞，未扣除共享块", "起点B 结束不含B 空闲B", gaps
        ),
    }


def collision(d):
    fields(d, "board_mm edge_mm gap_mm items")
    w, h = map(exact, numbers(d["board_mm"], 1e-9, 1e9, 2))
    edge = exact(num(d["edge_mm"]))
    gap = exact(num(d["gap_mm"]))
    boxes = []
    outer = []
    for name, p in records(d["items"], 160):
        fields(p, "center_mm body_mm side rotation_deg")
        side = ident(p["side"])
        require(side in {"top", "bottom", "both"}, "层别须为 top、bottom 或 both")
        x, y = map(exact, numbers(p["center_mm"], -1e9, 1e9, 2))
        a, b = (exact(v) / 2 for v in numbers(p["body_mm"], 1e-9, 1e9, 2))
        rot = integer(p["rotation_deg"], 0, 270)
        require(rot % 90 == 0, "仅支持整直角")
        if rot % 180:
            a, b = b, a
        margin = min(x - a, w - x - a, y - b, h - y - b)
        boxes.append((name, side, x, y, a, b))
        outer.append(
            [
                name,
                side,
                float(margin),
                float(margin - edge),
                "越界" if margin < 0 else "边距不足" if margin < edge else "未超限",
            ]
        )
    bad = []
    nearest = {}
    for (u, s, x, y, a, b), (v, t, i, j, c, e) in combinations(boxes, 2):
        if s != t and "both" not in (s, t):
            continue
        dx, dy = abs(x - i) - a - c, abs(y - j) - b - e
        sq = max(0, dx) ** 2 + max(0, dy) ** 2
        overlap = dx < 0 and dy < 0
        if overlap or sq < gap**2:
            bad.append(
                [
                    u,
                    v,
                    float(dx),
                    float(dy),
                    math.sqrt(sq),
                    "矩形重叠" if overlap else "间距不足",
                ]
            )
        for k, other in ((u, v), (v, u)):
            nearest[k] = min(nearest.get(k, (math.inf, "")), (sq, other))
    return {
        "edge": table(
            "按旋转后矩形外形与板边计算", "位号 层别 净距mm 余量mm 状态", outer
        ),
        "pairs": table(
            "轴向负值为投影重叠，两轴均负为碰撞",
            "位号一 位号二 X间隙mm Y间隙mm 净距mm 状态",
            bad,
        ),
        "near": table(
            "仅比较同面及贯穿件，重叠时距离为零",
            "位号 最近件 净距mm",
            [[k, v, math.sqrt(sq)] for k, (sq, v) in sorted(nearest.items())],
        ),
    }


def coverage(d):
    fields(d, "requirements tests budget_s")
    target = {k: integer(n, 1, 32) for k, n in records(d["requirements"], 128)}
    budget = integer(d["budget_s"], 0, 10**10)
    pool = {}
    for name, p in records(d["tests"], 128):
        fields(p, "seconds covers")
        covers = set(unique(p["covers"], 128))
        require(covers <= target.keys(), "测试引用未知要求 " + name)
        pool[name] = (integer(p["seconds"], 1, 10**8), covers)
    sources = {k: [] for k in target}
    spent = 0
    plan = []

    def gain(tags):
        return [k for k in sorted(tags) if len(sources[k]) < target[k]]

    while pool:
        candidates = []
        for name, (cost, tags) in pool.items():
            adds = gain(tags)
            if cost + spent <= budget and adds:
                candidates.append((-exact(len(adds)) / cost, cost, name, adds))
        if not candidates:
            break
        _, cost, name, adds = min(candidates)
        spent += cost
        _, tags = pool.pop(name)
        for k in tags:
            sources[k].append(name)
        plan.append([len(plan) + 1, name, cost, spent, budget - spent, ", ".join(adds)])
    matrix = []
    for key, n in target.items():
        have = len(sources[key])
        potential = sum(key in tags for _, tags in pool.values())
        reason = (
            "覆盖"
            if have >= n
            else "候选不足"
            if potential + have < n
            else "当前方案未覆盖"
        )
        matrix.append([key, n, have, ", ".join(sources[key]) or None, reason])
    return {
        "plan": table(
            "按每秒新增覆盖次数贪心选择，未证明最优",
            "次序 测试 耗时s 累计s 剩余s 新增覆盖",
            plan,
        ),
        "matrix": table(
            "按不同测试编号计次，不代表测试执行成功",
            "需求 目标次数 已选次数 测试项 状态",
            matrix,
        ),
        "unused": table(
            "未选候选及当前未满足项",
            "测试 耗时s 新增需求 额外所需s",
            [
                [name, s, ", ".join(gain(tags)) or None, max(0, spent + s - budget)]
                for name, (s, tags) in sorted(pool.items())
            ],
        ),
    }


PLANNING = {
    "G23": ("总线负载与突发", bus, "frames burst budget"),
    "G24": ("Flash 分区检查", flash, "layout conflicts gaps"),
    "G25": ("器件平面干涉", collision, "edge pairs near"),
    "G26": ("测试覆盖选排", coverage, "plan matrix unused"),
}
