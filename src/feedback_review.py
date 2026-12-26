"""双端网表中的反馈分压与不装位复核。仅估算理想直流值，不替代实测。"""

import re
from decimal import Decimal

from assembly_review import devices
from m18_facts import net_map


def resistance(text):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([kKM]?)Ω", text.strip())
    if not match:
        raise ValueError("仅接受明确的 Ω、kΩ 或 MΩ 阻值")
    return Decimal(match[1]) * {"": 1, "k": 1000, "K": 1000, "M": 1000000}[match[2]]


def verify(
    sch,
    pcb,
    *,
    controller,
    feedback,
    sense,
    upper,
    lower,
    ground,
    vref,
    target,
    expect_dnp=False,
    capacitors=(),
):
    """上下臂由原厂参考图指定。下臂排除 BOM 只允许用于明确指定的 0Ω 直反馈。"""
    if type(expect_dnp) is not bool:
        raise ValueError("需明确给出是否不装下臂")
    if len({controller, upper, lower, *capacitors}) != 3 + len(capacitors):
        raise ValueError("重复位号")
    vref, target = (Decimal(str(v)) for v in (vref, target))
    if not all(x.is_finite() and x > 0 for x in (vref, target)):
        raise ValueError("基准和目标电压须为正数")
    a, b = net_map(sch, strict=True), net_map(pcb, strict=True)
    aa, bb = devices(sch), devices(pcb)
    out = a[controller][sense]
    fb = a[controller][feedback]
    if len({out, ground, fb}) != 3:
        raise ValueError("反馈、输出或地已合并")

    def ends(data, net):
        return {(r, p) for r, pins in data.items() for p, n in pins.items() if n == net}

    for net in (out, fb):
        if ends(a, net) != ends(b, net):
            raise ValueError("原理图与 PCB 端点不同")
    if {r for r, _ in ends(a, fb)} != {controller, upper, lower, *capacitors} or len(
        ends(a, fb)
    ) != 3 + len(capacitors):
        raise ValueError("反馈节点存在额外或缺失支路")
    for ref in [controller, upper, lower, *capacitors]:
        if any(
            aa[ref].get(f) != bb[ref].get(f)
            for f in (
                "Supplier Part",
                "Manufacturer Part",
                "Value",
                "Add into BOM",
                "FOOTPRINT",
            )
        ):
            raise ValueError("器件属性不一致")
        if ref != controller and (
            a[ref] != b[ref]
            or len(a[ref]) != 2
            or set(a[ref].values()) != {fb, ground if ref == lower else out}
        ):
            raise ValueError("支路接线不符")
        flag = aa[ref].get("Add into BOM")
        if ref in capacitors:
            if not ref.startswith("C") or flag not in ("yes", "no"):
                raise ValueError("前馈电容信息不足")
        elif flag != ("no" if ref == lower and expect_dnp else "yes"):
            raise ValueError("装配状态与预期不符")
    ru = resistance(aa[upper]["Value"])
    if expect_dnp:
        if ru != 0:
            raise ValueError("下臂不装时只支持零欧直接反馈")
        rd = None
        value = vref
    else:
        rd = resistance(aa[lower]["Value"])
        if rd <= 0:
            raise ValueError("下臂阻值必须为正")
        value = vref * (1 + ru / rd)
    return {
        "output": out,
        "feedback": fb,
        "endpoints": len(ends(a, out)),
        "upper_ohms": str(ru),
        "lower_ohms": None if rd is None else str(rd),
        "bom_excluded": lower if expect_dnp else None,
        "ideal_volts": str(value),
        "nominal_match": value == target,
        "release": False,
    }
