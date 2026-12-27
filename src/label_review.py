"""跨版本核对原理图可见属性的位置。输入为官方接口逐页返回的图页文本。"""

from collections import Counter

from native_checks import name, number, require
from sheet_move_review import sheet


def _position(row):
    return [number(row.get(k), k) for k in ("x", "y")]


def _visible(rows):
    result = {}
    names = {}
    for key, (kind, r) in rows.items():
        if kind != "ATTR":
            continue
        owner = r.get("parentId")
        if (
            r.get("key") == "Designator"
            and owner in rows
            and rows[owner][0] == "COMPONENT"
        ):
            require(owner not in names, "器件位号属性重复")
            names[owner] = r.get("value")
        if not (r.get("keyVisible") or r.get("valueVisible")):
            continue
        if owner not in rows or rows[owner][0] != "COMPONENT":
            continue
        require(
            all(
                r.get(f) is None or type(r[f]) is bool
                for f in ("keyVisible", "valueVisible")
            ),
            "属性可见性无效",
        )
        rotation = r.get("rotation")
        result[name(key, "属性 ID")] = {
            "owner": name(owner, "父图元"),
            "field": name(r.get("key"), "属性名称"),
            "anchor": _position(r),
            "angle": number(0 if rotation is None else rotation, "角度") % 360,
            "alignment": r.get("align"),
            "visibility": [bool(r.get("keyVisible")), bool(r.get("valueVisible"))],
            "text": r.get("value"),
        }
    return result, names


def label_delta(before, after):
    """相对器件平移后再看文字。单独报告文本表达式，避免把表达式变化当作文字移动。"""
    uuid, old = sheet(before)
    other, new = sheet(after)
    require(uuid == other, "不能跨页比较标注")
    left, names = _visible(old)
    right, latest = _visible(new)
    changed = []
    texts = []
    moved = 0
    for key in sorted(left.keys() | right.keys()):
        x, y = left.get(key), right.get(key)
        base = x or y
        owner = base["owner"]
        info = {
            "id": key,
            "field": base["field"],
            "parent": owner,
            "ref": names.get(owner, latest.get(owner)),
        }
        if x is None or y is None:
            changed.append(
                {
                    **info,
                    "issues": ["新增或显现" if x is None else "删除或隐藏"],
                    "before": x,
                    "after": y,
                }
            )
            continue
        require(
            (x["owner"], x["field"]) == (y["owner"], y["field"]),
            "属性 ID 被不同器件或字段复用",
        )
        if x["text"] != y["text"]:
            texts.append({**info, "old": x["text"], "new": y["text"]})
        a, b = old[owner][1], new[owner][1]
        shift = [j - i for i, j in zip(_position(a), _position(b), strict=True)]
        drift = [
            j - i - d for i, j, d in zip(x["anchor"], y["anchor"], shift, strict=True)
        ]
        issues = []
        if any(abs(d) > 1e-6 for d in drift):
            issues.append("相对位移")
        if any(a.get(k) != b.get(k) for k in ("partId", "rotation", "isMirror")):
            issues.append("父图元变形或换件")
        for k, title in [
            ("angle", "角度"),
            ("alignment", "对齐"),
            ("visibility", "可见性"),
        ]:
            if x[k] != y[k]:
                issues.append(title)
        if issues:
            changed.append(
                {**info, "issues": issues, "before": x, "after": y, "drift": drift}
            )
        elif any(shift):
            moved += 1
    return {
        "page": uuid,
        "before": len(left),
        "after": len(right),
        "moved_with_owner": moved,
        "issues": dict(Counter(z for r in changed for z in r["issues"])),
        "changes": changed,
        "text_edits": texts,
        "release": False,
    }


def review_labels(pairs, expected):
    """每张图须有且只有一对回读，禁止只用当前页代表所有页面。"""
    require(
        isinstance(expected, list)
        and expected
        and all(isinstance(k, str) and k.strip() for k in expected)
        and len(set(expected)) == len(expected),
        "需要唯一的图页清单",
    )
    pages = {}
    for a, b in pairs:
        sheet_result = label_delta(a, b)
        key = sheet_result["page"]
        require(key in expected and key not in pages, "重复或意外图页")
        pages[key] = sheet_result
    require(len(pages) == len(expected), "回读缺页")
    return {
        "pages": [pages[k] for k in expected],
        "pending": sum(len(p["changes"]) for p in pages.values()),
        "expressions": sum(len(p["text_edits"]) for p in pages.values()),
        "release": False,
    }


def _bounds(box):
    require(isinstance(box, (list, tuple)) and len(box) == 4, "需要完整的图元包围盒")
    a, b, c, d = (number(v, "包围盒坐标") for v in box)
    require(a < c and b < d, "包围盒为空或倒置")
    return a, b, c, d


def _crosses(box, line, margin):
    # Liang–Barsky 裁切。线段以源文件坐标给出，源数据与 API 的 Y 轴方向相反。
    a, b, c, d = box
    lo, hi = 0.0, 1.0
    for axis, sign, lower, upper in [("X", 1, a, c), ("Y", -1, b, d)]:
        x = sign * number(line.get("start" + axis), "起点")
        y = sign * number(line.get("end" + axis), "终点")
        if x == y:
            if not lower - margin <= x <= upper + margin:
                return False
        else:
            p, q = sorted(
                ((lower - margin - x) / (y - x), (upper + margin - x) / (y - x))
            )
            lo = max(lo, p)
            hi = min(hi, q)
            if lo > hi:
                return False
    return True


def screen_labels(source, *, uuid, targets, boxes, margin):
    """用本页 API 包围盒筛查选定标注。margin 为导线中心线以外的检查范围，单位 10 mil。

    只对照随附的器件、文本和属性框及本页 LINE。相交为复查候选，仍需目视复核。
    """
    pg, rows = sheet(source)
    require(pg == name(uuid, "图页标识"), "不能混用图页")
    require(
        isinstance(boxes, dict) and boxes and isinstance(targets, list) and targets,
        "需提供文字及其邻近图元",
    )
    require(number(margin, "导线留量") >= 0, "留量不能为负")
    require(
        len(set(targets)) == len(targets) and set(targets) <= boxes.keys(),
        "标注重复或坐标不全",
    )
    bounds = {}
    empty = []
    for key, box in boxes.items():
        require(
            name(key, "图元 ID") in rows
            and rows[key][0] in ("COMPONENT", "ATTR", "TEXT"),
            "图元缺失或类型不支持",
        )
        kind, data = rows[key]
        if (
            key not in targets
            and kind == "ATTR"
            and data.get("value") in (None, "")
            and not data.get("keyVisible")
            and isinstance(box, (list, tuple))
            and len(box) == 4
            and all(number(v, "邻近图元边界") == 0 for v in box)
        ):
            empty.append(key)
            continue
        bounds[key] = _bounds(box)
    wires = [(key, r) for key, (kind, r) in rows.items() if kind == "LINE"]
    for key, line in wires:
        name(key, "导线图元")
        for field in ("startX", "startY", "endX", "endY"):
            number(line.get(field), "线段坐标")
    hits = []
    seen = set()
    for key in targets:
        kind, label = rows[key]
        require(
            kind == "ATTR"
            and (label.get("keyVisible") is True or label.get("valueVisible") is True),
            "目标不是可见属性",
        )
        require(
            label.get("parentId") in bounds
            and rows[label["parentId"]][0] == "COMPONENT",
            "缺少所属器件包围盒",
        )
        a, b, c, d = bounds[key]
        for other, (e, f, g, h) in bounds.items():
            if other == key or (other, key) in seen:
                continue
            w, t = min(c, g) - max(a, e), min(d, h) - max(b, f)
            if w > 1e-6 and t > 1e-6:
                seen.add((key, other))
                hits.append(
                    {
                        "label": key,
                        "other": other,
                        "kind": rows[other][0],
                        "width": w,
                        "height": t,
                    }
                )
        for wire, s in wires:
            if _crosses((a, b, c, d), s, margin):
                hits.append(
                    {
                        "label": key,
                        "other": wire,
                        "kind": "LINE",
                        "group": s.get("lineGroup"),
                    }
                )
    return {
        "page": pg,
        "targets": len(targets),
        "boxes": len(boxes),
        "lines": len(wires),
        "margin": margin,
        "empty_neighbors": empty,
        "candidates": hits,
        "release": False,
    }
