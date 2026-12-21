"""波形、坐标及机械数据的只读工具。"""

import math
from itertools import combinations, pairwise

from bench_tables import numbers, pairs, table
from engineering import exact, fields, ident, integer, num, pos, require, seq


def waveform(d):
    fields(d, "samples threshold")
    data = pairs(d["samples"])
    threshold = num(d["threshold"], -1e15)
    require(len(data) > 1, "需要至少两次采样")
    weighted = []
    pulses = []
    edges = []
    first = None
    for (t, v), (end, _) in pairwise(data):
        require(end > t, "采样时间必须递增")
        weighted.append((end - t, v))
        if v >= threshold and first is None:
            first = t
            if t != data[0][0]:
                edges.append([t, "上升"])
        if v < threshold and first is not None:
            pulses.append([first, t, t - first])
            first = None
            edges.append([t, "下降"])
    last, y = data[-1]
    if first is not None:
        pulses.append([first, last, last - first])
    if (first is not None) != (y >= threshold):
        edges.append([last, "上升" if y >= threshold else "下降"])
    duration = last - data[0][0]
    mean = math.fsum(t * v for t, v in weighted) / duration
    rms = math.sqrt(math.fsum(t * v * v for t, v in weighted) / duration)
    duty = 100 * math.fsum(x[2] for x in pulses) / duration
    return {
        "measure": table(
            "前值保持，等于阈值计高",
            "观测时长s 均值 有效值 高占比%",
            [[duration, mean, rms, duty]],
        ),
        "edges": table("采样点边沿", "时间s 方向", edges),
        "pulses": table("高电平片段，边界按观测区间截取", "起点s 终点s 时长s", pulses),
    }


def dimensions(value):
    x, y = numbers(value, 1e-9, 1e9, 2)
    return x, y


def points(items):
    require(isinstance(items, dict) and 0 < len(items) <= 256, "需要 1 至 256 个命名点")
    for name, xy in items.items():
        x, y = numbers(xy, -1e9, 1e9, 2)
        yield ident(name), x, y


def transform(d):
    fields(d, "points_mm rotation_deg mirror_x offset_mm board_mm")
    rot = integer(d["rotation_deg"], 0, 270)
    require(rot % 90 == 0 and type(d["mirror_x"]) is bool, "仅支持直角旋转和布尔镜像")
    dx, dy = numbers(d["offset_mm"], -1e9, 1e9, 2)
    w, h = dimensions(d["board_mm"])
    rows = []
    margins = []
    for name, x, y in points(d["points_mm"]):
        if d["mirror_x"]:
            x = -x
        for _ in range(rot // 90):
            x, y = -y, x
        x, y = exact(x) + exact(dx), exact(y) + exact(dy)
        rows.append([name, float(x), float(y)])
        m = min(x, y, exact(w) - x, exact(h) - y)
        margins.append([name, float(m), "越界" if m < 0 else "界内"])
    xs, ys = zip(*(r[1:] for r in rows))
    return {
        "map": table("先反转 X，再逆时针旋转，最后平移", "位号 X/mm Y/mm", rows),
        "bounds": table(
            "中心点包围框",
            "左mm 右mm 下mm 上mm",
            [[min(xs), max(xs), min(ys), max(ys)]],
        ),
        "edge": table("中心点到矩形板边，不含器件轮廓", "位号 边距mm 位置", margins),
    }


def panel(d):
    fields(d, "sheet_mm unit_mm gap_mm margin_mm")
    w, h = map(exact, dimensions(d["sheet_mm"]))
    a, b = map(exact, dimensions(d["unit_mm"]))
    gap = exact(num(d["gap_mm"]))
    margin = exact(num(d["margin_mm"]))
    width, height = w - 2 * margin, h - 2 * margin
    require(min(width, height) > 0, "工艺边占满板面")
    counts = []
    spare = []
    for angle, x, y in [(0, a, b), (90, b, a)]:
        nx, ny = (width + gap) // (x + gap), (height + gap) // (y + gap)
        counts.append([angle, nx, ny, nx * ny])
        spare.append(
            [
                angle,
                float(width - nx * x - max(nx - 1, 0) * gap),
                float(height - ny * y - max(ny - 1, 0) * gap),
            ]
        )
    best = max(counts, key=lambda c: c[-1])
    return {
        "grid": table("统一方向矩形阵列", "旋转° 列 行 总数", counts),
        "spare": table("扣除工艺边后的轴向余量", "旋转° X/mm Y/mm", spare),
        "yield": table(
            "只比较两种方向，不含混排",
            "方向° 块数 板材利用率%",
            [
                [
                    best[0] if best[-1] else None,
                    best[-1],
                    float(best[-1] * a * b * 100 / (w * h)),
                ]
            ],
        ),
    }


def holes(d):
    fields(d, "board_mm centers_mm diameters_mm clearance_mm")
    w, h = map(exact, dimensions(d["board_mm"]))
    pts = list(points(d["centers_mm"]))
    dia = d["diameters_mm"]
    require(
        isinstance(dia, dict) and dia.keys() == d["centers_mm"].keys(),
        "孔径与孔中心必须一一对应",
    )
    margin = exact(num(d["clearance_mm"]))
    radii = {k: exact(pos(v)) / 2 for k, v in dia.items()}
    edge = []
    for name, x, y in pts:
        x, y = exact(x), exact(y)
        g = min(x, y, w - x, h - y) - radii[name]
        edge.append([name, float(g), "不足" if g < margin else "满足"])
    nearest = {}
    bad = []
    for (a, x, y), (b, i, j) in combinations(pts, 2):
        rr = radii[a] + radii[b]
        dist2 = (exact(x) - exact(i)) ** 2 + (exact(y) - exact(j)) ** 2
        g = math.sqrt(dist2) - float(rr)
        if dist2 < (margin + rr) ** 2:
            bad.append([a, b, g])
        for u, v in [(a, b), (b, a)]:
            nearest[u] = min(nearest.get(u, (math.inf, "")), (g, v))
    return {
        "edge": table("圆孔到板边", "孔号 余距mm 判定", edge),
        "nearest": table(
            "按孔壁间距取最近孔",
            "孔号 邻孔 间隙mm",
            [[k, v, g] for k, (g, v) in nearest.items()],
        ),
        "conflicts": table("孔间距不足，负值表示重叠", "孔一 孔二 间隙mm", bad),
    }


def connector(d):
    fields(d, "expected observed")

    def labels(data):
        return [ident(x) if x is not None else None for x in seq(data)]

    a, b = labels(d["expected"]), labels(d["observed"])
    require(len(a) == len(b), "连接器针数不同")
    forward = [i for i, (x, y) in enumerate(zip(a, b), 1) if x != y]
    reverse = [i for i, (x, y) in enumerate(zip(a, b[::-1]), 1) if x != y]
    choices = []
    for i in forward:
        options = [str(j) for j, v in enumerate(b, 1) if v == a[i - 1]]
        choices.append(
            [
                i,
                a[i - 1],
                " / ".join(options) or "缺失",
                "重复" if len(options) > 1 else "唯一" if options else "缺失",
            ]
        )
    return {
        "pins": table(
            "正向逐针比对，空值为 NC",
            "脚号 预期 观察 判定",
            [
                [i, x, y, "不同" if x != y else "相同"]
                for i, (x, y) in enumerate(zip(a, b), 1)
            ],
        ),
        "orientation": table(
            "仅比较顺序，不自动换脚",
            "次序 差异数",
            [["正序", len(forward)], ["逆序", len(reverse)]],
        ),
        "lookup": table("差异项对应的候选脚号", "脚号 预期 观察位置 唯一性", choices),
    }


SPATIAL = {
    "G09": ("采样波形", waveform, "measure edges pulses"),
    "G10": ("坐标变换", transform, "map bounds edge"),
    "G11": ("矩形拼板试排", panel, "grid spare yield"),
    "G12": ("圆孔间距", holes, "edge nearest conflicts"),
    "G13": ("连接器针序", connector, "pins orientation lookup"),
}
