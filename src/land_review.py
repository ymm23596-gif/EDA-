"""按原厂推荐尺寸和实放焊盘量化差异。尺寸均为标称值，不直接放行。"""

import math

from native_checks import name, number, require

MIL = 0.0254


def _positive(val):
    require(number(val, "尺寸") > 0, "尺寸必须为正")
    return val


def _context(row, drawing, count):
    require(len(row) == 8 and len(row[7]) == count, "焊盘数与预期不符")
    ref = name(row[0], "位号")
    parent = name(row[2], "器件图元")
    pads = row[7]
    require(
        all(len(p) == 12 and name(p[7], "图元").startswith(parent) for p in pads)
        and len({p[7] for p in pads}) == len({p[0] for p in pads}) == count,
        "焊盘 ID、编号或所属器件异常",
    )
    for p in pads:
        name(p[0], "引脚号")
        for v in p[3:6]:
            number(v, "焊盘位置或方向")
    require(
        drawing.get("ref") == ref
        and type(drawing.get("page")) is int
        and drawing["page"] >= 1,
        "图纸页码或器件不符",
    )
    return {
        "ref": ref,
        "source": name(drawing.get("source"), "图纸出处"),
        "page": drawing["page"],
        "layer": row[5],
        "unit": "mm",
        "release": False,
    }


def pair_land(row, drawing):
    """两个实心矩形贴片焊盘。沿连心线测长，垂直于连心线测宽。"""
    result = _context(row, drawing, 2)
    a, b = row[7]
    require(
        row[5] in (1, 2)
        and all(
            p[2] == row[5]
            and p[8] is None
            and p[6][0] == "RECT"
            and len(p[6]) == 4
            and p[6][3] == 0
            for p in [a, b]
        ),
        "仅支持同侧无孔、直角矩形贴片焊盘",
    )
    dx = b[3] - a[3]
    dy = b[4] - a[4]
    pitch = math.hypot(dx, dy) * MIL
    axis = math.degrees(math.atan2(dy, dx))
    sizes = []
    for p in [a, b]:
        delta = abs(math.remainder(axis - p[5], 180))
        require(min(delta, abs(delta - 90)) <= 1e-6, "焊盘主轴和连心线不平齐")
        dims = [_positive(v) * MIL for v in p[6][1:3]]
        sizes.append(dims if delta < 45 else dims[::-1])
    require(sizes[0] == sizes[1], "两端尺寸不相同")
    along, across = sizes[0]
    require(pitch > along, "焊盘重叠或相接")
    source = {k: _positive(drawing[k]) for k in ("along", "across", "gap")}
    real = {"along": along, "across": across, "gap": pitch - along}
    for d in (source, real):
        d["pitch"] = d["gap"] + d["along"]
        d["span"] = d["pitch"] + d["along"]
    # 以两脚中点重合为假设，只计算两个矩形在一侧的共有面积。
    common = (
        max(0, min(real["span"], source["span"]) - max(real["gap"], source["gap"])) / 2
    )
    area = common * min(across, source["across"])
    result.update(
        actual=real,
        drawing=source,
        delta={k: real[k] - v for k, v in source.items()},
        area_overlap_mm2=area,
        drawn_fraction=min(1.0, area / (source["along"] * source["across"])),
        limit="两组焊盘按中点对齐。面积比仅指推荐矩形被现有矩形覆盖的比例，未评估元件端子、锡膏或公差。",
    )
    return result


def single_row_header(row, drawing):
    """直排方针与居中圆孔，逐脚核对脚距和标称对角余隙。"""
    count = drawing.get("count")
    require(type(count) is int and count >= 2, "排针位数无效")
    result = _context(row, drawing, count)
    pads = {p[0]: p for p in row[7]}
    require(set(pads) == {str(i + 1) for i in range(count)}, "必须由 1 开始连续编号")
    pins = [pads[str(i + 1)] for i in range(count)]
    value = _positive(drawing["hole"])
    pitch = _positive(drawing["pitch"])
    diag = math.sqrt(2) * _positive(drawing["pin_side"])
    first = pins[0]
    last = pins[-1]
    dx = last[3] - first[3]
    dy = last[4] - first[4]
    span = math.hypot(dx, dy)
    require(span > 0, "首尾焊盘重叠")
    pos = 0
    checks = []
    for i, p in enumerate(pins):
        drill = p[8]
        require(
            p[2] == 12
            and p[9] is True
            and p[10:] == [0, 0]
            and isinstance(drill, list)
            and len(drill) == 2
            and drill[0] == "ROUND",
            "需要居中圆形金属化通孔",
        )
        x = p[3] - first[3]
        y = p[4] - first[4]
        along = (x * dx + y * dy) / span
        require(
            abs(x * dy - y * dx) / span <= 1e-6 and (not i or along > pos),
            "不是有序直排",
        )
        actual = _positive(drill[1]) * MIL
        gap = (along - pos) * MIL if i else None
        checks.append(
            {
                "pin": p[0],
                "hole": actual,
                "hole_delta": actual - value,
                "pitch": gap,
                "pitch_delta": gap - pitch if i else None,
                "diametral_margin": actual - diag,
            }
        )
        pos = along
    result.update(
        pins=checks,
        nominal_diagonal=diag,
        drawing_hole=value,
        drawing_pitch=pitch,
        limit="按圆孔直径减方针对角线，未计成品孔、镀层、针脚及装配公差。",
    )
    return result
