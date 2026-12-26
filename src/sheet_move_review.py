"""原理图局部平移复核。输入为 CLI 回读的原始图页和网表。"""

import json
from collections import Counter

from m18_facts import net_map
from native_checks import number, require


def sheet(raw):
    result = {}
    lines = raw.rstrip().splitlines()
    for idx, line in enumerate(lines):
        if not line.strip():
            continue
        info, sep, body = line.partition("||")
        require(sep and (body.endswith("|") or idx == len(lines) - 1), "原理图数据截断")
        h = json.loads(info)
        key = h.get("id")
        require(key not in result, "重复图元")
        result[key] = (h["type"], json.loads(body.removesuffix("|")))
    kind, header = next(iter(result.values()), (None, {}))
    require(
        kind == "DOCHEAD"
        and header.get("docType") == "SCH_PAGE"
        and header.get("uuid"),
        "图页头缺失",
    )
    return header["uuid"], result


def translation(before, after, targets, delta, bounds, net_before, net_after):
    page, a = sheet(before)
    other, b = sheet(after)
    require(
        page == other and targets and len(set(targets)) == len(targets),
        "图页或对象清单不一致",
    )
    dx, dy = delta
    for n in (*bounds, dx, dy):
        number(n, "坐标")
    x0, y0, x1, y1 = bounds
    require(x0 < x1 and y0 < y1, "无效区域")
    issues = []

    def check(key, x, y):
        if (
            x is None
            or y is None
            or not (x0 <= number(x, key) <= x1 and y0 <= number(y, key) <= y1)
        ):
            issues.append(["越界或定位缺失", key])

    def segments(data, key, x, y):
        pairs = Counter()
        for kind, v in data.values():
            if kind != "LINE" or v.get("lineGroup") != key:
                continue
            pts = tuple(
                sorted((v[f + "X"] + x, v[f + "Y"] + y) for f in ["start", "end"])
            )
            if data is b:
                for p in pts:
                    check(key, *p)
            pairs[pts] += 1
        return pairs

    for key in targets:
        kind, r = a[key]
        if key not in b or b[key][0] != kind:
            issues.append(["图元丢失", key])
            continue
        t = b[key][1]
        if kind == "COMPONENT":
            check(key, t["x"], t["y"])
            if (r["x"] + dx, r["y"] + dy) != (t["x"], t["y"]) or any(
                r.get(f) != t.get(f) for f in ["partId", "rotation", "isMirror"]
            ):
                issues.append(["器件位置或属性改变", key])
        elif kind == "WIRE":
            old = segments(a, key, dx, dy)
            if not old or old != segments(b, key, 0, 0):
                issues.append(["线段不守恒", key])
        else:
            raise ValueError("不支持的平移对象")

    def attrs(data):
        return {
            i: v
            for i, (k, v) in data.items()
            if k == "ATTR"
            and v.get("parentId") in targets
            and (v.get("keyVisible") or v.get("valueVisible"))
        }

    prior = attrs(a)
    current = attrs(b)
    for i, v in prior.items():
        if (
            i not in current
            or any(v.get(k) != current[i].get(k) for k in ["parentId", "key"])
            or (v.get("value") and v.get("value") != current[i].get("value"))
        ):
            issues.append(["标注丢失或内容改变", i])
    for i, v in current.items():
        if v.get("keyVisible") or v.get("value"):
            check(i, v.get("x"), v.get("y"))
    pins = net_map(net_before, strict=True)
    if not pins or pins != net_map(net_after, strict=True) or net_before != net_after:
        issues.append(["网表发生变化", page])
    return {
        "page": page,
        "targets": len(targets),
        "attributes": len(current),
        "issues": issues,
        "passed": not issues,
    }
