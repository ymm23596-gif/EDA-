"""多焊盘、叠层、覆铜、引脚和分页检查。只在内存构造 CLI 返回值。"""

import json
import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import native_checks as nc
from m18_facts import net_map

NET = "PROTEL NETLIST 2.0\n(\nGND\nJ-1-7 SHIELD Passive\nC1-2\n)\n(\nVCC\nC1-1\n)\n"
LAYERS = [
    {"layerId": i, "kind": kind, "thickness": t, "zIndex": z}
    for z, (i, kind, t) in enumerate(
        ((1, "copper", 1.38), (361, "dielectric", 60), (2, "copper", 1.38))
    )
]


def capture():
    rows = [("DOCHEAD", None, dict(docType="PCB", uuid="board"))]
    for layer in LAYERS:
        rows.append(("LAYER_PHYS", ["LAYER_PHYS", layer["layerId"]], dict(layer)))
    for uid, ref in (("a", "J-1"), ("b", "C1")):
        rows += [
            ("COMPONENT", uid, dict(x=0 if uid == "a" else 120, y=50, layerId=1, angle=-90)),
            ("ATTR", uid + "0", dict(key="Designator", value=ref, parentId=uid)),
        ]
    for idx, (uid, pin, net) in enumerate(
        [("a", "7", "GND"), ("a", "7", "GND"), ("b", "2", "GND"), ("b", "1", "VCC"), ("a", "8", "")]
    ):
        rows.append(("PAD_NET", ["PAD_NET", uid, pin, str(idx)], dict(padNet=net)))
    rows.extend(
        [
            (
                "LINE",
                "l",
                dict(netName="GND", layerId=1, startX=0, startY=50, endX=120, endY=50, width=8),
            ),
            (
                "VIA",
                "v",
                dict(
                    netName="GND",
                    viaType="NORMAL",
                    centerX=60,
                    centerY=50,
                    viaDiameter=24,
                    holeDiameter=12,
                ),
            ),
            ("POUR", "p", dict(layerId=2, netName="GND", path=[[0, 0, 90, 70]])),
            ("POURED", ["POURED", "p"], dict(pourFill=[dict(fill=True, path=[[0, 0, 90, 70]])])),
        ]
    )
    return rows


def source(rows):
    def line(k, uid, b):
        h = {"type": k}
        if uid:
            h["id"] = json.dumps(uid) if isinstance(uid, list) else uid
        return json.dumps(h) + "||" + json.dumps(b)

    return "|\n".join(line(*row) for row in rows)


def analyze(rows=None, layers=None, uuid="board"):
    return nc.pcb_readback(source(rows or capture()), {"layers": layers or LAYERS}, NET, uuid)


def run():
    blocked = []

    def reject(label, fn):
        try:
            fn()
        except ValueError:
            blocked.append(label)
        else:
            raise AssertionError(label)

    board = analyze()
    assert not any(board["issues"].values()) and board["pad_rows"] == 5

    def check(b=board, sch=NET, drc=None, **kw):
        return nc.checked_board(
            b,
            sch,
            [],
            [] if drc is None else drc,
            kw.pop("rats", 0),
            stable=kw.pop("stable", True),
            **kw,
        )

    assert check(positions={"J-1": [0, 50, 1, 270], "C1": [120, 50, 1, 270]})["clear"]
    assert not check(positions={})["clear"] and not check(stable=False)["clear"]
    assert not check(rats=1)["clear"]
    pkt = dict(items=[{"net": "GND"}], hasMore=True, nextCursor="a", total=2)
    assert nc.ratlines(pkt, lambda c: dict(items=[{}], hasMore=False)) == 2
    assert nc.ratlines(dict(items=[], hasMore=False, total=0)) == 0
    reject("飞线分页循环", lambda: nc.ratlines({**pkt, "total": 5}, lambda c: {**pkt, "total": 5}))
    reject("飞线明细丢失", lambda: nc.ratlines(dict(items=[], hasMore=False, total=1)))
    reject("飞线零值冒用", lambda: nc.ratlines(dict(items=[], hasMore=False, total=False)))
    reject("飞线未翻页", lambda: nc.ratlines(pkt))
    reject(
        "分页总数变化", lambda: nc.ratlines(pkt, lambda c: dict(items=[], hasMore=False, total=1))
    )
    group = [{"count": 2, "list": [{"count": 2, "list": [{"errorType": "gap"}] * 2}]}]
    assert check(drc=group)["issues"]["drc"] == {"gap": 2} and not check(drc=group)["clear"]
    reject("空违规组", lambda: nc.details([dict(list=[])]))
    reject("违规总数不符", lambda: nc.details([dict(group[0], count=1)]))
    reject("未识别的详情", lambda: nc.details([{}]))
    reject("PCB 身份漂移", lambda: analyze(uuid="other"))
    reject("文档中途截断", lambda: list(nc.records(source(capture())[:-1])))
    reject("重复逻辑脚", lambda: net_map(NET.replace("C1-2", "C1-2\nC1-2"), strict=True))
    reject("空网络块", lambda: net_map(NET + "(\nBAD\n)", strict=True))
    reject("异常厚度", lambda: analyze(layers=[dict(LAYERS[0], thickness=True)]))
    drift = analyze(layers=[dict(LAYERS[0], thickness=2), *LAYERS[1:]])
    assert drift["issues"]["layer_differences"] == [1] and not check(drift)["clear"]
    changes = check(sch=NET.replace("VCC", "OTHER"))["issues"]["net_differences"]
    assert changes == [dict(ref="C1", pin="1", before="OTHER", after="VCC")]

    def alter(kind, fields, index=0):
        rows = capture()
        [v for k, _, v in rows if k == kind][index].update(fields)
        return analyze(rows)

    assert alter("PAD_NET", {"padNet": "VCC"}, 1)["issues"]["pad_conflicts"] == [["J-1", "7"]]
    assert alter("PAD_NET", {"padNet": "GND"}, 3)["issues"]["pad_differences"][0]["pin"] == "1"
    assert not check(alter("POURED", {"pourFill": []}))["clear"]
    assert not check(alter("POURED", {"pourFill": [{"fill": False, "path": [[0]]}]}))["clear"]
    rows = capture()
    rows[-1][1][-1] = "missing"
    assert analyze(rows)["issues"]["orphan_fills"] == 1 and not check(analyze(rows))["clear"]
    assert not nc.board_delta(board, alter("LINE", {"startX": 120, "endX": 0}))
    diff = nc.board_delta(board, alter("LINE", {"startY": 45, "endY": 45}))
    assert diff["routes"][0]["changed"]["lines"] == {"added": 1, "removed": 1}
    assert set(nc.board_delta(board, drift)) == {"stack"}
    assert nc.board_delta(board, alter("VIA", {"centerY": 60}))["routes"][0]["net"] == "GND"
    assert not nc.board_delta(board, deepcopy(board))
    return {
        "来源": "合成 CLI 读回",
        "违规叶条目": 2,
        "飞线页数": 2,
        "结构异常拦截": blocked,
        "同脚多焊盘": "同网接纳，异网报冲突",
        "等长平移": diff,
        "反向重画": "无差异",
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
