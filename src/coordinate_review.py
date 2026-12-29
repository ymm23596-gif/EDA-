"""原理图局部错位修订的只读复核。只接收 CLI 源码文本和回读数据。"""

from collections import Counter
from copy import deepcopy

from m18_facts import net_map
from native_checks import name, number, require, signature
from sheet_move_review import sheet

EPS = 1e-5


def _additions(base, data):
    require(base.keys() <= data.keys(), "图元丢失")
    additions = Counter()
    for key in data.keys() - base.keys():
        kind, row = data[key]
        require(
            kind == "ATTR"
            and row.get("parentId") in base
            and row.get("parentId")
            and not row.get("keyVisible")
            and not row.get("valueVisible")
            and row.get("x") is None
            and row.get("y") is None
            and (
                (row.get("key") == "Relevance" and row.get("value") == "[]")
                or (
                    row.get("key") == "Symbol"
                    and isinstance(row.get("value"), str)
                    and row["value"]
                )
            ),
            "出现非预期属性或图元",
        )
        additions[signature(row)] += 1
    return additions


def _point(v, x, y):
    return round(number(v[x], x), 5), round(number(v[y], y), 5)


def _wires(data):
    result = {}
    for key, (kind, v) in data.items():
        if (
            kind == "LINE"
            and v.get("lineGroup")
            and data.get(v["lineGroup"], [None])[0] == "WIRE"
        ):
            result[key] = (_point(v, "startX", "startY"), _point(v, "endX", "endY"))
    return result


def _contact(edge, other):
    """区分端部相接、T 形、正交穿越与共线重叠。"""
    (x0, y0), (x1, y1) = edge
    (u0, v0), (u1, v1) = other
    lx, hx = sorted((x0, x1))
    ly, hy = sorted((y0, y1))
    lu, hu = sorted((u0, u1))
    lv, hv = sorted((v0, v1))
    xmin, xmax = max(lx, lu), min(hx, hu)
    ymin, ymax = max(ly, lv), min(hy, hv)
    if xmax < xmin or ymax < ymin:
        return "apart"
    require(
        (lx == hx or ly == hy) and (lu == hu or lv == hv), "待核对象附近有非正交导线"
    )
    if xmin < xmax or ymin < ymax:
        return "overlap"
    point = xmin, ymin
    return (point in edge, point in other)


def _ends(data, pins):
    result = {}
    require(isinstance(pins, dict) and pins, "缺少引脚读回")
    for owner, rows in pins.items():
        require(
            data.get(owner, [None])[0] == "COMPONENT"
            and isinstance(rows, dict)
            and rows,
            "引脚归属为空或不是器件",
        )
        for key, xy in rows.items():
            name(key, "引脚 ID")
            require(
                key.startswith(owner + "-")
                and key not in result
                and isinstance(xy, (tuple, list))
                and len(xy) == 2,
                "引脚数据异常",
            )
            x, y = _point(xy, 0, 1)
            result[key] = (owner, (x, -y))
    return result


def _warnings(items):
    require(isinstance(items, list), "缺少 ERC 读回")
    groups = Counter()
    for row in items:
        require(
            isinstance(row, dict) and row.get("type") == "warn",
            "存在 ERC 错误或未知级别",
        )
        entries = row.get("primitives")
        require(isinstance(entries, list) and entries, "警告无法定位")
        ids = []
        for obj in entries:
            require(isinstance(obj, dict), "警告图元无效")
            ids.append(
                (name(obj.get("sheet"), "图页"), name(obj.get("primitiveId"), "图元"))
            )
        groups[name(row.get("rule"), "规则"), tuple(sorted(ids))] += 1
    return groups


def _account_names(base, actual, changes, known):
    """只接受试写已观察到且逐字段声明的空名称。原始图元不作任何过滤。"""
    require(isinstance(known, (list, tuple)), "附加字段清单无效")
    pending = {}
    for record in known:
        require(isinstance(record, dict), "空名称记录无效")
        owner = name(record.get("parentId"), "所属图元")
        require(
            owner in changes
            and owner not in pending
            and base.get(owner, [None])[0] == "COMPONENT"
            and record.get("key") == "Name"
            and "value" in record
            and record["value"] is None
            and not record.get("keyVisible")
            and not record.get("valueVisible")
            and not any(
                k == "ATTR" and v.get("parentId") == owner and v.get("key") == "Name"
                for k, v in base.values()
            ),
            "禁止改写、覆盖或重复声明名称",
        )
        pending[owner] = signature(record)
    remaining = actual.copy()
    for key in actual.keys() - base.keys():
        k, row = actual[key]
        if k != "ATTR" or row.get("key") != "Name":
            continue
        require(
            pending.pop(row.get("parentId"), None) == signature(row),
            "出现未经试写确认的空名称",
        )
        remaining.pop(key)
    require(not pending, "应保留的客户端名称字段丢失")
    return remaining


def coordinate_review(
    before,
    control,
    after,
    changes,
    old_pins,
    new_pins,
    net_before,
    net_after,
    erc_before,
    erc_after,
    *,
    generated_names=(),
):
    """在独立副本原样保存作对照。changes 使用图页坐标，引脚使用 API 坐标。

    对器件仅允许沿导线方向移动。每个改动的线端都必须随唯一引脚同步移动，
    其他支路及相交关系保持不变。结果不包含制造或电气放行。
    """
    page, base = sheet(before)
    ref, untouched = sheet(control)
    new, actual = sheet(after)
    require(
        page == ref == new and None in base and None in untouched and None in actual,
        "比对图页不同",
    )
    implicit = _additions(base, untouched)
    require(
        all(untouched[k] == base[k] for k in base if k is not None),
        "原样保存改变了已有对象",
    )
    require(isinstance(changes, dict) and changes, "缺少变更计划")
    require(_warnings(erc_before) == _warnings(erc_after), "ERC 警告范围发生变化")
    remaining = _account_names(base, actual, changes, generated_names)
    require(implicit == _additions(base, remaining), "客户端补写字段与独立对照不符")
    original = _wires(base)
    final = _wires(actual)
    require(original.keys() == final.keys(), "导线集合改变")
    allowed = {
        "COMPONENT": {"x", "y"},
        "ATTR": {"x", "y"},
        "LINE": {"startX", "startY", "endX", "endY"},
    }
    expected = deepcopy(base)
    stats = Counter()
    for key, plan in changes.items():
        require(key in base and isinstance(plan, dict) and plan, "计划引用了未知对象")
        kind, row = expected[key]
        require(kind in allowed and plan.keys() <= allowed[kind], "只允许变更坐标")
        if kind == "LINE":
            require(key in original, "目标不属于导线")
        stats[kind] += 1
        for field, entry in plan.items():
            require(
                isinstance(entry, (list, tuple)) and len(entry) == 2,
                "旧值与目标值必须同时提供",
            )
            first, last = entry
            require(
                number(first, field) == number(row[field], field)
                and abs(number(last, field) - first) > EPS,
                "坐标基线不匹配或没有变化",
            )
            row[field] = last
    require(
        all(actual[k] == expected[k] for k in base if k is not None), "发生计划外变更"
    )
    require(
        net_before == net_after
        and net_map(net_before, strict=True)
        and net_map(net_before, strict=True) == net_map(net_after, strict=True),
        "网表变化或缺失",
    )
    a, b = _ends(base, old_pins), _ends(actual, new_pins)
    require(
        a.keys() == b.keys()
        and {i for i in changes if base[i][0] == "COMPONENT"} <= old_pins.keys(),
        "未读回全部移动对象的引脚",
    )
    moves = {}
    for pin, (owner, source) in a.items():
        parent, dest = b[pin]
        require(parent == owner, "引脚归属改变")
        old = _point(base[owner][1], "x", "y")
        newpos = _point(actual[owner][1], "x", "y")
        require(
            all(abs(dest[i] - source[i] - (newpos[i] - old[i])) < EPS for i in (0, 1)),
            "引脚未随器件一起移动",
        )
        if source != dest:
            require(source not in moves, "移动引脚存在共点")
            moves[source] = dest
    require(len(set(moves.values())) == len(moves), "新位置出现重合引脚")
    captured = Counter()
    touched = set(original) & changes.keys()
    for key in touched:
        edge = original[key]
        other = final[key]
        axis = [i for i in (0, 1) if edge[0][i] != edge[1][i]]
        require(
            len(axis) == 1
            and all(other[0][i] == other[1][i] for i in (0, 1) if i not in axis),
            "导线退化或产生斜线",
        )
        axis = axis[0]
        require(
            (edge[0][axis] - edge[1][axis]) * (other[0][axis] - other[1][axis]) > 0,
            "导线折返或归零",
        )
        for old, end in zip(edge, other):
            if old != end:
                require(moves.get(old) == end, "线端没有跟随对应引脚")
                captured[old] += 1
        for j, segment in original.items():
            if j == key or (j in touched and j < key):
                continue
            require(
                _contact(edge, segment) == _contact(other, final[j]),
                "导线相交或分支关系改变",
            )
    require(all(captured[p] == 1 for p in moves), "引脚接线缺失或移动了分支点")
    return {
        "page": page,
        "compared": len(base) - 1,
        "edits": dict(stats),
        "native_fields": sum(implicit.values()),
        "moved_pins": len(moves),
        "unchanged_netlist": True,
        "generated_names": len(generated_names),
        "warning_groups": len(erc_after),
        "release": False,
    }
