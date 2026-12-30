"""将 PCB 文档、实放焊盘、封装引用和过孔读数绑定。拒绝无来源的跨版本拼接。"""

import math
from dataclasses import dataclass

from native_checks import compound, name, number, records, require


@dataclass(frozen=True)
class Placement:
    uuid: str
    components: dict
    pads: dict
    vias: dict
    absent_attributes: list
    precision: list


def _ident(value, field):
    name(value, field)
    require(value == value.strip(), f"{field}有首尾空格")
    return value


def _table(rows, size, label, index=0):
    result = {}
    for r in rows:
        require(isinstance(r, (list, tuple)) and len(r) == size, f"{label}列数异常")
        key = _ident(r[index], label)
        require(key not in result, f"{label}重复")
        result[key] = r
    return result


def _equal(a, b, label, tol=1e-6):
    require(abs(number(a, label) - number(b, label)) <= tol, f"{label}回读不符")


def _source(text, expected):
    parts, via, attr, mapping = {}, {}, {}, {}
    for kind, uid, d in records(text):
        if kind == "DOCHEAD":
            require(d["uuid"] == expected, "工程板标识不符")
        elif kind == "COMPONENT":
            parts[_ident(uid, "器件 ID")] = d
        elif kind == "VIA":
            via[_ident(uid, "过孔 ID")] = d
        elif kind == "PAD" and d.get("layerId") in (1, 2):
            raise ValueError("存在独立单层焊盘，需补充板级检查")
        elif kind in {"FILL", "POLY", "ARC", "LINE", "STRING", "REGION"} and d.get(
            "layerId"
        ) in (7, 8):
            raise ValueError("存在单独绘制的板级助焊图形，不能仅按封装处理")
        elif kind == "ATTR" and d["key"] in {"Footprint", "Designator"}:
            k = d["parentId"], d["key"]
            require(k not in attr, "器件属性重复")
            attr[k] = d["value"]
        elif kind == "PAD_NET":
            owner, pin, local = compound(uid, kind, 4)
            key = _ident(owner, "所属器件") + _ident(local, "封装局部 ID")
            require(
                key not in mapping and isinstance(d["padNet"], str), "物理焊盘映射冲突"
            )
            mapping[key] = (owner, _ident(pin, "焊盘编号"), local, d["padNet"])
    require(
        parts and mapping and not (via.keys() & mapping.keys()),
        "PCB 映射不全或 ID 冲突",
    )
    return parts, via, attr, mapping


def _via(row, raw, changes):
    uid, net, x, y, hole, outer, kind, mask = row
    require(type(kind) is int and kind == 0, "仅支持普通通孔")
    require(
        isinstance(net, str) and (mask is None or isinstance(mask, dict)),
        "过孔网络或阻焊属性无效",
    )
    require(0 < number(hole, "孔径") <= number(outer, "外径"), "过孔尺寸异常")
    x, y = number(x, "过孔 X"), number(y, "过孔 Y")
    if raw is not None:
        require(
            raw["viaType"] == "NORMAL" and raw["netName"] == net, "过孔种类或网络不符"
        )
        _equal(x, raw["centerX"], "过孔 X")
        _equal(y, raw["centerY"], "过孔 Y")
        for key, readback in [("holeDiameter", hole), ("viaDiameter", outer)]:
            exact = number(raw[key], key)
            if abs(exact - readback) > 1e-6:
                require(
                    abs(math.trunc((exact + 1e-9) * 10) / 10 - readback) < 1e-6,
                    "过孔尺寸跨版本或单位不符",
                )
                changes.append(
                    {"id": uid, "field": key, "source": exact, "api": readback}
                )
        hole, outer = raw["holeDiameter"], raw["viaDiameter"]
        require(0 < hole < outer, "普通板级过孔缺环")
    return {
        "id": uid,
        "net": net,
        "xy": [x, y],
        "hole": hole,
        "outer": outer,
        "mask": mask,
    }


def bind(text, uuid, rows, live_parts, masks, via_rows):
    """实放器件行、独立读回的 [器件ID, 位号, 封装UUID]、掩膜行和过孔行必须齐全。"""
    parts, raw_vias, attrs, mapping = _source(text, _ident(uuid, "PCB UUID"))
    live = _table(live_parts, 3, "实放器件")
    observed = _table(rows, 8, "器件行", 2)
    require(live.keys() == parts.keys() == observed.keys(), "器件集合不同")
    masks = _table(masks, 11, "掩膜记录", 2)
    vias_in = _table(via_rows, 8, "过孔记录")
    pads, refs, omitted = {}, set(), []
    for cid, row in observed.items():
        ref, lib, _, x, y, side, angle, ps = row
        _ident(lib, "封装")
        _ident(ref, "位号")
        require(
            ref not in refs and attrs.get((cid, "Designator")) == ref,
            "位号、图元映射冲突",
        )
        refs.add(ref)
        require(list(live[cid]) == [cid, ref, lib], "实放封装引用冲突")
        if (cid, "Footprint") not in attrs:
            omitted.append(ref)
        else:
            require(attrs[cid, "Footprint"] == lib, "封装属性与实放引用冲突")
        require(type(side) is int and side in (1, 2), "器件层别不支持")
        for val, field in zip((x, y, side, angle), ("x", "y", "layerId", "angle")):
            _equal(val, parts[cid][field], field)
        for pid, p in _table(ps, 12, "焊盘 ID", 7).items():
            require(pid not in pads and pid in mapping, "未知焊盘或重复归属")
            owner, num, local, net = mapping[pid]
            require((cid, p[0], p[1]) == (owner, num, net), "焊盘脚号、网络或归属冲突")
            require(type(p[2]) is int and p[2] in (12, side), "焊盘层别不符")
            for v in p[3:6]:
                number(v, "焊盘坐标或角度")
            require(pid in masks, "焊盘缺掩膜回读")
            m = masks[pid]
            require(
                list(m[:8]) == [ref, cid, pid, net, p[2], p[3], p[4], p[6]],
                "掩膜行与焊盘不一致",
            )
            require(
                not m[9] and type(m[10]) is int and m[10] == 0, "不支持特殊叠层焊盘"
            )
            require(m[8] is None or isinstance(m[8], dict), "掩膜格式异常")
            pads[pid] = {
                "id": pid,
                "owner": owner,
                "local": local,
                "ref": ref,
                "pin": num,
                "net": net,
                "layer": p[2],
                "xy": list(p[3:5]),
                "angle": p[5],
                "shape": p[6],
                "hole": p[8],
                "plated": p[9],
                "mask": m[8],
            }
    require(pads and masks.keys() == pads.keys(), "实放焊盘清单不完整")
    extras = mapping.keys() - pads.keys()
    require(vias_in.keys() == raw_vias.keys() | extras, "板级或封装内过孔集合不一致")
    vias, precision = {}, []
    for vid, row in vias_in.items():
        via = _via(row, raw_vias.get(vid), precision)
        if vid in extras:
            owner, pin, local, net = mapping[vid]
            require(
                owner in observed and pin == local and net == via["net"],
                "封装内过孔归属冲突",
            )
            via.update(owner=owner, ref=observed[owner][0], local=local)
        vias[vid] = via
    return Placement(uuid, observed, pads, vias, sorted(omitted), precision)
