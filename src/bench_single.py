"""七项独立换算工具。只解释指定编码，保留原始输入。"""

import re

from bench_tables import numbers, table
from engineering import exact, fields, ident, integer, require, seq, unique


def resistor(d):
    fields(d, "marks")
    rows = []
    for mark in unique(d["marks"]):
        match = re.fullmatch(r"([0-9]{0,6})([RKM])([0-9]{0,6})", mark)
        require(
            match and (match[1] or match[3]), "仅支持大写 R、K、M 小数点标法 " + mark
        )
        ohm = (
            exact((match[1] or "0") + "." + (match[3] or "0"))
            * {"R": 1, "K": 1000, "M": 10**6}[match[2]]
        )
        rows.append([mark, float(ohm)])
    return {"decode": table("按 R/K/M 指定单位解析", "标识 电阻Ω", rows)}


def capacitor(d):
    fields(d, "codes")
    rows = []
    for code in unique(d["codes"]):
        require(
            re.fullmatch(r"[1-9][0-9][0-6]", code),
            "只接受两位有效数字和 0 至 6 的 pF 倍率",
        )
        pf = int(code[:2]) * 10 ** int(code[-1])
        rows.append([code, pf, pf / 1000, pf / 1e6])
    return {
        "decode": table("三位十进制电容码，特殊标法需查手册", "编码 pF nF μF", rows)
    }


def references(d):
    fields(d, "ranges")
    seen = set()
    rows = []
    for token in unique(d["ranges"]):
        m = re.fullmatch(
            r"([A-Za-z]{1,12})([0-9]{1,6})(?:-([A-Za-z]{1,12})([0-9]{1,6}))?", token
        )
        require(m and (not m[3] or m[3] == m[1]), "位号或前缀不一致 " + token)
        a, b = m[2], m[4] or m[2]
        width = len(a) if a.startswith("0") else 0
        require(
            (width == 0 and not b.startswith("0")) or width == len(b), "补零宽度不一致"
        )
        require(
            int(a) <= int(b) and len(seen) + int(b) - int(a) + 1 <= 4096,
            "范围逆序或超过 4096 项",
        )
        refs = [m[1] + str(n).zfill(width) for n in range(int(a), int(b) + 1)]
        for ref in refs:
            require(ref.casefold() not in seen, "位号重叠 " + ref)
            seen.add(ref.casefold())
        rows.append([token, len(refs), ", ".join(refs)])
    return {"expand": table("按闭区间展开并检查重复", "原文 个数 位号", rows)}


def units(d):
    fields(d, "unit values")
    factors = {"mm": 1, "mil": 0.0254, "um": 0.001, "in": 25.4}
    unit = ident(d["unit"])
    require(unit in factors, "单位使用 mm、mil、um 或 in")
    rows = []
    for v in numbers(d["values"]):
        mm = exact(v) * exact(factors[unit])
        rows.append([v, *[float(mm / exact(f)) for f in factors.values()]])
    return {"convert": table("长度换算，输入单位 " + unit, "原值 mm mil μm inch", rows)}


def bits(d):
    fields(d, "bits value fields")
    width = integer(d["bits"], 1, 32)
    value = integer(d["value"], 0, (1 << width) - 1)
    used = 0
    rows = []
    parts = d["fields"]
    require(isinstance(parts, dict) and 0 < len(parts) <= width, "请列出位域")
    for name, v in parts.items():
        ident(name)
        lo, hi = seq(v, 2)
        lo = integer(lo, 0, width - 1)
        hi = integer(hi, lo, width - 1)
        mask = ((1 << (hi - lo + 1)) - 1) << lo
        require(not used & mask, "位域重叠 " + name)
        used |= mask
        rows.append([name, lo, hi, hex(mask), (value & mask) >> lo])
    return {
        "extract": table(
            "位 0 为最低位，未命名位置保留值 " + hex(value & ~used),
            "名称 起位 止位 掩码 无符号值",
            rows,
        )
    }


def endian(d):
    fields(d, "hex_bytes")
    value = ident(d["hex_bytes"])
    require(
        re.fullmatch(r"[0-9a-fA-F]{2}(?: [0-9a-fA-F]{2}){0,7}", value),
        "需要 1 到 8 个空格分隔的十六进制字节",
    )
    data = bytes.fromhex(value)
    return {
        "interpret": table(
            "整数按十进制文本保留精度",
            "顺序 无符号 有符号",
            [
                [
                    label,
                    str(int.from_bytes(data, order)),
                    str(int.from_bytes(data, order, signed=True)),
                ]
                for order, label in [("big", "大端"), ("little", "小端")]
            ],
        )
    }


def gain(d):
    fields(d, "db")
    return {
        "ratios": table(
            "幅度换算假定相同阻抗",
            "增益dB 幅度比 功率比",
            [[v, 10 ** (v / 20), 10 ** (v / 10)] for v in numbers(d["db"], -600, 600)],
        )
    }


SINGLE = {
    "T10": ("电阻标识解码", resistor, "decode"),
    "T11": ("电容标识解码", capacitor, "decode"),
    "T12": ("位号区间展开", references, "expand"),
    "T13": ("PCB 长度换算", units, "convert"),
    "T14": ("寄存器位域提取", bits, "extract"),
    "T15": ("字节序解读", endian, "interpret"),
    "T16": ("分贝与倍率换算", gain, "ratios"),
}
