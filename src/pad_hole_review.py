"""核实异形贴片焊盘的孔字段冲突。只读，不能替代钻孔文件或工厂确认。"""

from native_checks import name, number, require

EPS = 1e-6


def _round_hole(val):
    require(
        isinstance(val, list)
        and len(val) == 2
        and val[0] == "ROUND"
        and number(val[1], "孔径") > 0,
        "预期圆孔读数",
    )
    return val[1]


def _row(probe):
    a, b, d = (probe.get(k) for k in ("created", "again", "document"))
    require(
        all(
            isinstance(item, dict)
            and {"x", "y", "shape", "layer", "hole"} <= item.keys()
            for item in (a, b, d)
        )
        and "expected" in probe,
        "缺少创建、重新查询或文档证据",
    )
    for key in ("x", "y", "layer", "shape"):
        require(a[key] == b[key] == d[key], "控制样本位置、层或外形不一致")
    number(a["x"], "X")
    number(a["y"], "Y")
    require(
        type(a["layer"]) is int and a["hole"] == probe["expected"],
        "创建时孔属性或层不符",
    )
    return a, b, d


def _control(probe, through):
    a, b, d = _row(probe)
    require(a == b, "对照组重新查询结果异常")
    if through:
        diameter = _round_hole(a["hole"])
        raw = d["hole"]
        require(
            a["layer"] == 12
            and a["shape"] == "ELLIPSE"
            and isinstance(raw, dict)
            and raw.get("holeType") == "ROUND"
            and raw.get("width") == raw.get("height") == diameter,
            "真实通孔对照异常",
        )
    else:
        require(
            a["shape"] == "RECT"
            and a["layer"] in (1, 2)
            and a["hole"] is None
            and d["hole"] is None,
            "无孔矩形对照异常",
        )


def _outline(points):
    require(
        isinstance(points, list)
        and len(points) >= 9
        and points[2] == "L"
        and len(points) % 2 == 1,
        "需要闭合直边多边形",
    )
    nums = [number(v, "边界") for v in points[:2] + points[3:]]
    xy = list(zip(nums[::2], nums[1::2]))
    require(xy[0] == xy[-1] and len(set(xy)) >= 3, "轮廓没有闭合或已退化")
    return xy


def _original(placements):
    original = {}
    for row in placements:
        require(isinstance(row, list) and len(row) == 8, "器件记录错误")
        ref = name(row[0], "位号")
        for p in row[7]:
            require(isinstance(p, list) and len(p) == 12, "缺少焊盘信息")
            if p[6][0] != "POLYGON":
                continue
            key = ref + "." + name(p[7], "焊盘图元 ID")
            require(
                key not in original
                and p[7].startswith(row[2])
                and p[2] in (1, 2)
                and not any(p[10:]),
                "多边形归属、层或孔偏移不符",
            )
            original[key] = p
    return original


def review_polygon_reads(placements, batches):
    """用同轮矩形、通孔对照及临时焊盘比较孔径，始终保留原始差异。

    placements 格式同 footprint_review。batches 每批提供 commands、rows、
    rolledBack、restored。commands 按测试名索引，形状来自原焊盘平移，
    另含对应工程库记录的 library_hole。仅处理单层直边多边形。
    """
    pads = _original(placements)
    require(pads and isinstance(batches, list) and batches, "缺少贴片多边形或回滚记录")
    seen = set()
    result = []
    for batch in batches:
        require(
            batch.get("rolledBack") is True
            and batch.get("restored") is True
            and "problem" not in batch,
            "试验异常或尚未确认回滚",
        )
        items = batch.get("rows")
        require(
            isinstance(items, list) and all(isinstance(x, dict) for x in items),
            "缺少逐项记录",
        )
        probes = {name(p.get("name"), "试验编号"): p for p in items}
        require(
            len(probes) == len(items) and {"rect", "through"} <= probes.keys(),
            "试验重复或缺少对照",
        )
        _control(probes["rect"], False)
        _control(probes["through"], True)
        commands = batch.get("commands")
        require(
            isinstance(commands, dict)
            and commands
            and commands.keys() == probes.keys() - {"rect", "through"},
            "输入与结果未逐项对应",
        )
        for key, cmd in commands.items():
            require(key in pads and key not in seen, "重复或未知焊盘")
            seen.add(key)
            pad = pads[key]
            a, b, d = _row(probes[key])
            require(
                cmd["library_hole"] is None
                and cmd["hole"] is None
                and a["hole"] is None
                and d["hole"] is None,
                "工程库或测试样本存在钻孔",
            )
            require(
                a["layer"] == pad[2] == cmd["layer"]
                and a["shape"] == cmd["shape"][0] == "POLYGON"
                and type(pad[9]) is bool
                and cmd["plated"] is d["plated"] is pad[9],
                "测试焊盘类型不符",
            )
            left, right = _outline(pad[6][1]), _outline(cmd["shape"][1])
            require(
                len(left) == len(right)
                and all(
                    abs(new[j] - old[j] - (a[k] - pad[j + 3])) <= EPS
                    for old, new in zip(left, right)
                    for j, k in enumerate(("x", "y"))
                ),
                "试验轮廓并非原图平移",
            )
            actual = _round_hole(pad[8])
            repeat = _round_hole(b["hole"]) if b["hole"] is not None else None
            delta = None if repeat is None else abs(actual - repeat)
            result.append(
                {
                    "key": key,
                    "api_mil": actual,
                    "probe_mil": repeat,
                    "delta_mil": delta,
                    "same_reading": delta is not None and delta <= EPS,
                    "conflict_reproduced": repeat is not None,
                }
            )
    require(seen == pads.keys(), "缺少待核多边形的对照试验")
    return {
        "batches": len(batches),
        "observations": result,
        "reproduced": sum(row["conflict_reproduced"] for row in result),
        "same_readings": sum(row["same_reading"] for row in result),
        "pending": len(result),
        "release": False,
        "limit": "仅核对孔字段读数。未确定实际钻孔，不得用于制造放行。",
    }
