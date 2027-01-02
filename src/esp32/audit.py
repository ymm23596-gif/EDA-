"""仅处理由专业版 CLI 回传的快照，不接收工程路径或执行画板命令。"""

from collections import Counter
import json
from native_checks import board_delta, pcb_readback, ratlines, records, require
from m18_facts import net_map
from routing_style import inspect_routes
from .layout import layout
from .stack import MIL, verify
from .design import circuit
from .legend import silk


def expected():
    parts = circuit()["parts"]
    pins = {r: {k: n for k, n in v["nets"].items() if n} for r, v in parts.items()}
    duplicate = {("U1", "39"): 9, ("J1", "7"): 4}
    pads = {
        r: sorted([k, n or "", duplicate.get((r, k), 1)] for k, n in v["nets"].items())
        for r, v in parts.items()
    }
    return pins, pads


def verify_endpoints(schematic, pcb, physical):
    pins, pads = expected()
    require(schematic == pcb == pins, "原理图、PCB 与设计声明不一致")
    require(physical == pads, "多焊盘映射或 NC 不一致")
    return {
        "parts": len(pins),
        "connected": sum(map(len, pins.values())),
        "nets": len({n for p in pins.values() for n in p.values()}),
        "pads": sum(i[2] for v in pads.values() for i in v),
    }


def check(before, after, sch, sheets, pads, uuid):
    require(sch["erc"] == [] and len(sheets) == 2, "原理图检查")
    nc = []
    for s in sheets:
        marks = [
            b["parentId"]
            for h, b in (
                map(json.loads, l.rstrip("|").split("||", 1))
                for l in s.splitlines()
                if l.strip()
            )
            if h["type"] == "ATTR"
            and b.get("key") == "NO_CONNECT"
            and b.get("value") == "yes"
        ]
        require(len(set(marks)) == len(marks), "重复 NC")
        nc.append(len(marks))
    require(nc == [7, 1], "NC 数量或图页不符")
    views = []
    for r in (before, after):
        require(r["drc"] == [] and ratlines(r["rats"]) == 0, "DRC 或飞线未清零")
        v = pcb_readback(r["src"], r["stack"], r["net"], uuid)
        thickness = verify(r["stack"])
        require(not any(v["issues"].values()), "焊盘、图层、网络或铜区不一致")
        require(v["planes"] == [[15, "GND", True], [16, "3V3", True]], "内层未重建")
        views.append(v)
    require(not board_delta(*views), "重开后的布局或布线有变化")
    result = verify_endpoints(
        net_map(sch["net"], strict=True), v["pins"], v["pad_counts"]
    )
    for ref, (x, y, rotation) in layout()["places"].items():
        a, b, side, angle = v["anchors"][ref]
        require(
            side == 1
            and abs(a * MIL - x) < 0.005
            and abs(b * MIL - y) < 0.005
            and (angle - rotation) % 360 == 0,
            "位置不符 " + ref,
        )
    rows = list(records(after["src"]))
    outlines = [
        b["path"]
        for k, _, b in rows
        if k == "POLY" and b["layerId"] == 11 and b["locked"]
    ]
    require(
        v["mask"] == ["green"]
        and len(outlines) == 1
        and outlines[0][0] == "R"
        and [round(x * MIL, 3) for x in outlines[0][1:]] == [0, 40, 65, 40, 0, 2],
        "板框或阻焊色不符",
    )
    require(
        sorted([round(i * MIL, 3) for i in p[:4]] + [p[4]] for p in v["holes"])
        == [[x, y, 3.2, 3.2, "ROUND"] for x in (4, 61) for y in (4, 36)],
        "安装孔不符",
    )
    lines = [b for k, _, b in rows if k == "LINE"]
    vias = [b for k, _, b in rows if k == "VIA"]
    require(
        len(v["routes"]) == result["nets"]
        and all(
            b["width"] in (8, 10, 15, 18) and b["layerId"] in (1, 2) for b in lines
        ),
        "走线层、遗留避让区或线宽",
    )
    style = inspect_routes(v["routes"], pads)
    require(not style, f"走线风格异常 {style[:3]}")
    plan = silk(pads, vias)

    def printed(b):
        return (
            b.get("text", b.get("value")),
            round(b["x"], 1),
            round(b["y"], 1),
            b["angle"] % 360,
            b["fontSize"],
        )

    def matches(observed, targets):
        require(len(observed) == len(targets), "丝印数量")
        for name, x, y, angle, size in targets:
            require(
                any(
                    t == name
                    and abs(a - x) < 0.16
                    and abs(b - y) < 0.16
                    and angle == u
                    and size == z
                    for t, a, b, u, z in observed
                ),
                "丝印偏移 " + name,
            )

    matches(
        [
            printed(b)
            for k, _, b in rows
            if k == "STRING" and b["layerId"] == 3 and not b["mirror"]
        ],
        plan["labels"],
    )
    matches(
        [
            printed(b)
            for k, _, b in rows
            if k == "ATTR" and b["key"] == "Designator" and b["valueVisible"]
        ],
        plan["refs"].values(),
    )
    return dict(
        result,
        nc=sum(nc),
        native_erc=0,
        native_drc=0,
        ratlines=0,
        reopen_differences=0,
        outline_mm=[65, 40],
        holes_mm=[3.2] * 4,
        mask=v["mask"][0],
        thickness_including_mask_mm=thickness,
        copper_layers=[1, 15, 16, 2],
        planes=v["planes"],
        segments=len(lines),
        routing_style_issues=len(style),
        vias=len(vias),
        widths_mil=dict(Counter(q["width"] for q in lines)),
        silk_labels=len(plan["labels"]),
        per_net_vias=dict(sorted(Counter(q["netName"] for q in vias).items())),
    )
