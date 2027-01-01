"""主控、流程、专项、工作台和入口共用的验证索引。只列本仓库的公开程序与案例。"""

import re
from collections import defaultdict

import controller

# 一个主案例可覆盖同组多个动作。这里另列跨模块的关键回归。
SHARED = {
    "CLI": "src/workbench.py",
    "MCP": "src/eda_mcp.py",
    "HTML": "src/bench_report.py",
}
ENTRY_NAMES = {"CLI": "命令行", "MCP": "本地模型接口", "HTML": "离线报告"}
EXTRA = {
    164: "M01 M04 M09 M14 CLI MCP",
    165: "M01 M04 M05 M09 M14 G04 CLI MCP",
    166: "M01 M04 M09 CLI",
    167: "M03 M04 M05 M06 M07 M08 M09 CLI",
    163: "CLI MCP " + " ".join(f"G{i:02}" for i in range(1,27)) + " T01 T04 T07 " + " ".join(f"T{i}" for i in range(10,21)),
    162: "M01 M04 M09 M14 CLI MCP",
    161: "M01 M04 CLI MCP",
    160: "M05 M07 M09 S2 S4",
    159: "M05 M07 M09 S3 S4 S6",
    158: "M05 M07 M09 S3 S4",
    157: "M03 M08 M09 S8 S11",
    156: "M05 M08 M09 S3 S8 S11",
    155: "M03 M05 M08 M09 S8 S11",
    154: "M05 M08 M09 S3 S11",
    153: "M04 M09 M18",
    152: "M04 M09",
    151: "M04 M09 M12",
    150: "M04 M09 M12",
    149: "M04 M09",
    148: "M04 M09 M18",
    147: "M04 M09",
    146: "M04 M09",
    145: "M04 M09 M12",
    144: "M03 M04 M09",
    143: "M08 M09",
    142: "M05 M09 S4",
    141: "M04 M09 M12 M18 S10",
    140: "M04 M09 M12 S11",
    139: "M03 M04 M05 M09 M14 S10 S11",
    138: "M04 M09 M12 S11 S12",
    137: "M03 M04 M05 M09 M15 S10 S11",
    136: "M03 M05 M08 M09 S3 S8 S11",
    135: "M05 M07 M08 M09 S2 S4",
    134: "M07 M09 S4",
    133: "M02 M03 M09 S10",
    132: "M03 M15 S10",
    131: "M07 M08 M09",
    130: "M02 M03 M08 M09 M27 S8 S11 S12",
    129: "M04 M09 M27",
    128: "M04 M05 M11 M18 M27",
    127: "M07 M09 S3 S4 S6",
    126: "M04 M09 M27",
    125: "M07 M08 M09 S4",
    124: "M01 M09 M11 M14 S10 S13 CLI",
    123: "M01 M04 M06 M07 M08 M09 HTML",
    122: "M01 M04 M05 M09 M18 M27 S10 S13 HTML CLI",
    121: "M00 HTML CLI",
    120: "G01 G02 G03 G04 G05 G06 G07 G08 G09 G10 G11 G12 G13 G14 G15 G16 G17 G18 G19 G20 G21 G22 G23 G24 G25 G26 T01 T04 T07 T10 T11 T12 T13 T14 T15 T16 T17 T18 T19 T20 CLI MCP HTML",
    119: "M19 M20 M21 M22 M23 M24 M25 M26 M27 M28 S15 S16 S17 S18 S19 S20 S21 S22 S23 S24 S25 S26 S27 S28 MCP HTML",
    118: "S1 S2 S3 S4 S5 S6 S7 S8 S9 S10 S11 S12 S13 S14",
    117: "M05 M06 M07 M08 M09 M10 M11 M12 M13 M14 M15 M16 M17 M18",
    116: "M02 M03 M04 M05 M06 M07 M08 M09",
}
CROSS = {
    "M00": (34, 38, 41, 51, 57, 62, 63, 115),
    "M01": (31, 32, 38, 57),
    "M02": (32, 39, 42, 51, 57),
    "M03": (32, 39, 52),
    "M04": (32, 44, 46, 47, 51, 52),
    "M05": (32, 44, 45, 47),
    "M06": (32, 44, 45),
    "M07": (32, 46, 48),
    "M08": (32, 40, 44),
    "M09": (32, 44, 45, 47, 58),
    "M10": (32, 43),
    "M11": (33, 37, 40, 42, 43, 64),
    "M12": (34, 38, 41, 43, 57, 91),
    "M13": (31, 48, 49),
    "M14": (32, 48, 52, 57),
    "M15": (58, 59, 61),
    "M16": (59, 64),
    "M17": (50, 60),
    "M18": (37, 43, 46),
    "S1": (32, 62),
    "S2": (62,),
    "S3": (62,),
    "S4": (62,),
    "S5": (62,),
    "S6": (62, 63),
    "S7": (32,),
    "S8": (39, 42),
    "S9": (48, 54, 55, 57),
    "S10": (32, 58),
    "S11": (39, 52),
    "S12": (43, 91),
    "S13": (49, 59),
    "S14": (58, 59, 61),
    "CLI": (95, 100, 106, 110, 114),
    "MCP": (53, 54, 55, 56, 79, 95, 110, 114),
    "HTML": (79, 80, 95, 106, 110, 114),
}
# 编号起止、核心案例、增强案例
BATCHES = (
    (1, 3, 0, 101),
    (4, 9, 96, 102),
    (10, 12, 97, 103),
    (13, 18, 98, 104),
    (19, 22, 107, 111),
    (23, 26, 108, 112),
)


def components():
    from workbench import GROUPS, STANDALONE

    return (*controller.CASES, *GROUPS, *STANDALONE, *SHARED)


def case_numbers(code):
    if code not in components():
        raise ValueError(f"未知组成编号 {code}")
    cases = {36, 115}
    if code in controller.CASES:
        cases.add(controller.CASES[code])
        if code in controller.EXTENSIONS:
            cases.update((79, 80, 91))
    elif code.startswith(("G", "T")):
        cases.update((95, 110, 114))
        n = int(code[1:])
        if code.startswith("G"):
            for low, high, base, extra in BATCHES:
                if low <= n <= high:
                    cases.update((base or 91 + n, extra))
                    break
            else:
                raise ValueError(f"工具组缺少测试映射 {code}")
        elif n < 10:
            cases.update((92 + n // 3, 101))
        else:
            cases.update((99, 105) if n <= 16 else (109, 113))
    cases.update(CROSS.get(code, ()))
    cases.update(n for n, ids in EXTRA.items() if code in ids.split())
    return sorted(cases)


def build(root, selected=None):
    from workbench import catalog

    cat = catalog()
    group = {k: name for name, entries in cat["parts"].items() for k in entries}
    all_codes = components()
    if (
        len(all_codes) != len(set(all_codes))
        or set(group) != {SHARED.get(k, k) for k in all_codes}
        or len(group) != cat["total"]
        or len(group) != 100
    ):
        raise ValueError("组成标识缺失、重复或与工作台不一致")
    by_number = defaultdict(list)
    for path in sorted((root / "tests").glob("case-*/run.py")):
        m = re.fullmatch(r"case-([0-9]+)-.+", path.parent.name)
        if m and path.is_file():
            by_number[int(m[1])].append(path.parent.name)
    codes = all_codes if selected is None else tuple(selected)
    if not codes or len(set(codes)) != len(codes) or not set(codes) <= set(all_codes):
        raise ValueError("请选择有效且不重复的组成编号")
    records = []
    for code in codes:
        if code == "M00":
            name, source = "主控", "src/controller.py"
        elif code in controller.CASES:
            source = f"src/{code.lower()}.py"
            title = (root / f"modules/{code}.md").read_text("utf-8-sig").splitlines()[0]
            match = re.fullmatch(r"(?:# )?【" + code + r" · (.+)】", title.strip())
            if not match:
                raise ValueError(f"{code} 标题异常")
            name = match[1]
        elif code in SHARED:
            name, source = ENTRY_NAMES[code], SHARED[code]
        else:
            from workbench import FAMILIES, LEGACY, NAMES, ORIGINAL, SINGLE

            name = NAMES[code]
            if code in ORIGINAL:
                fn = LEGACY[ORIGINAL[code][1]][1]
            elif code in FAMILIES or code in SINGLE:
                fn = (FAMILIES | SINGLE)[code][1]
            else:
                fn = next(op for ids, op in LEGACY.values() if code in ids)
            source = "src/" + fn.__module__ + ".py"
        if not (root / source).is_file():
            raise ValueError(f"{code} 缺少程序 {source}")
        names = []
        for num in case_numbers(code):
            if len(by_number[num]) != 1:
                raise ValueError(f"{code} 案例 {num} 缺失或重复")
            names.append(by_number[num][0])
        records.append(
            {
                "code": code,
                "name": name,
                "category": group[SHARED.get(code, code)],
                "source": source,
                "cases": names,
            }
        )
    return records


def plan(root, selected=None):
    records = build(root, selected)
    names = sorted(
        {n for row in records for n in row["cases"]}, key=lambda s: int(s.split("-")[1])
    )
    return {"parts": records, "case_count": len(names), "cases": names}
