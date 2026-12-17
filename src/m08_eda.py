"""M08 原生证据。先核实走线，再读回覆铜、文本并执行详细 DRC。"""

import hashlib
import json
from collections import Counter

from m01 import query
from m07_eda import snapshot as routing_snapshot
from m07_eda import verify_geometry

from m09_eda import DRC_DETAIL

READ = DRC_DETAIL + """
const uuid = __CLI__.args.uuid;
if ((await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid !== uuid) throw Error("PCB 不符");
const pours = (await eda.pcb_PrimitivePour.getAll()).map(p=>({
    id:p.getState_PrimitiveId(), net:p.getState_Net(), layer:p.getState_Layer(),
    preserve:p.getState_PreserveSilos(), outline:p.getState_ComplexPolygon().getSource()
}));
const copper = (await eda.pcb_PrimitivePoured.getAll()).map(p=>({
    parent:p.getState_PourPrimitiveId(),layer:p.getState_Layer(),
    areas:p.getState_PourFills().map(a=>({id:a.id,path:a.path.getSource(),fill:a.fill,width:a.lineWidth}))
}));
const strings = (await eda.pcb_PrimitiveString.getAll()).map(t=>[
    t.getState_Layer(),t.getState_Text(),t.getState_X(),t.getState_Y(),
    t.getState_FontSize(),t.getState_LineWidth(),t.getState_Mirror()
]);
const violations = drcDetails(await eda.pcb_Drc.check(true,false,true));
if ((await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid !== uuid) throw Error("检查期间切板");
return {uuid,pours,copper,strings,violations};
"""


def snapshot(client, session, s):
    current = routing_snapshot(client, session, s)
    # 丝印、非铜层线条允许变化，铜层图元与原生网表仍需与 M07 一致。
    verify_geometry(current, s, s)
    raw = current["data"]["netlist"].encode()
    if hashlib.sha256(raw).hexdigest() != s["netlist_sha256"]:
        raise ValueError("原生网表变化，需重跑 M07")
    data = query(
        client,
        "invoke",
        "--session",
        session,
        "--timeout",
        "25000",
        "--code",
        READ,
        "--args",
        json.dumps({"uuid": s["pcb_uuid"]}),
    )
    if data["uuid"] != s["pcb_uuid"] or not isinstance(data.get("violations"), list):
        raise ValueError("目标板或详细 DRC 响应无效")
    for k in ("pours", "copper", "strings"):
        data[k].sort(key=lambda x: json.dumps(x, sort_keys=True))
    digest = hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()
    return {"sha256": digest, "data": data}


def verify(s, r, snap, add):
    if not snap or snap["sha256"] != r.get("readback_sha256"):
        raise ValueError("缺失或过期的收尾快照")
    data = snap["data"]
    if data["violations"]:
        add("原生 DRC 有未决项", "DRC")
    layers = s["registration"]["layer_ids"]
    parents = {p["id"]: p for p in data["pours"]}
    if any(p["preserve"] is not False for p in parents.values()):
        add("保留孤岛", "原生覆铜")
    filled = {(c["parent"], a["id"]) for c in data["copper"] if c.get("parent") for a in c["areas"]}
    if (
        not filled
        or {p for p, a in filled} != set(parents)
        or filled != {(p["native_id"], p["area_id"]) for p in r["copper"]}
    ):
        add("实际填充清单不一致", "原生覆铜")
    for p in r["copper"]:
        native = parents.get(p["native_id"], {})
        if native.get("net") != p["net"] or native.get("layer") != layers[p["layer"] - 1]:
            add("网络或层号不匹配", p["id"])
    native = Counter(tuple(row) for row in data["strings"] if row[0] in (3, 4))
    declared = Counter()
    for text in r["silk"]:
        if text.get("native"):
            row = text["native"]
            declared[tuple(row)] += 1
            if (
                row[0] != (3 if text["side"] == "top" else 4)
                or row[1] != text["text"]
                or row[6] != text["mirror"]
            ):
                add("原生丝印不符", text["text"])
    if native != declared:
        add("丝印文本清单不一致", "原生丝印")
