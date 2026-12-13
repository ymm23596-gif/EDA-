"""M07 只读快照与单位配准。"""

import hashlib
import json
from collections import Counter

from m01 import query
from m02 import text_value
from m05 import positive
from m06_eda import positions
from m06_geometry import xy

READ = """
const uuid = __CLI__.args.uuid;
if ((await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid !== uuid) throw Error("PCB 不符");
const line = p => [p.getState_Net(),p.getState_Layer(),p.getState_StartX(),p.getState_StartY(),
                   p.getState_EndX(),p.getState_EndY(),p.getState_LineWidth()];
const lines = (await eda.pcb_PrimitiveLine.getAll()).map(line);
const arcs = (await eda.pcb_PrimitiveArc.getAll()).map(p=>[...line(p),p.getState_ArcAngle()]);
const vias = (await eda.pcb_PrimitiveVia.getAll()).map(p=>[p.getState_Net(),p.getState_X(),
    p.getState_Y(),p.getState_Diameter(),p.getState_HoleDiameter(),p.getState_ViaType()]);
const netlist = await eda.pcb_Net.getNetlist();
if ((await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid !== uuid) throw Error("读取期间切板");
return {uuid,lines,arcs,vias,netlist};
"""


def snapshot(client, session, source):
    uuid = source["pcb_uuid"]
    if positions(client, session, uuid) != source["native_positions"]:
        raise ValueError("元件发生移动，需重跑 M06")
    for cls in ("Line", "Arc", "Via"):
        doc = query(
            client, "doc", "api", "--class-name", "PCB_Primitive" + cls, "--method-name", "getAll"
        )
        if not doc.get("returns") or any(p["required"] for p in doc["params"]):
            raise ValueError("图元 API 需重新核实")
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
        json.dumps({"uuid": uuid}),
    )
    if data["uuid"] != uuid or not text_value(data["netlist"]):
        raise ValueError("原生 PCB 或网表缺失")
    for key in ("lines", "arcs", "vias"):
        data[key].sort(key=json.dumps)
    raw = json.dumps(data, sort_keys=True, allow_nan=False).encode()
    return {"sha256": hashlib.sha256(raw).hexdigest(), "data": data}


def verify_native(snap, source, record):
    if not snap or snap["sha256"] != record["readback_sha256"]:
        raise ValueError("缺失或过期的布线快照")
    verify_geometry(snap, source, record)


def verify_geometry(snap, source, record):
    """校验已配准的铜层图元。收尾后允许非铜层图形变化。"""
    cfg, data = record["registration"], snap["data"]
    scale = positive(cfg["mm_per_unit"], "单位比例")
    origin = xy(cfg["origin"])
    layers = cfg["layer_ids"]
    if len(layers) != len(source["stack"]["layers"]) or len(set(layers)) != len(layers):
        raise ValueError("铜层映射不完整")
    if cfg["y_sign"] not in (-1, 1) or cfg["angle_sign"] not in (-1, 1) or not text_value(cfg["ref"]):
        raise ValueError("坐标系和弧角方向待配准")

    def point(x, y):
        return ((x - origin[0]) * scale, (y - origin[1]) * scale * cfg["y_sign"])

    def key(*values):
        return tuple(round(v, 5) if isinstance(v, (int, float)) else v for v in values)

    native, declared = Counter(), Counter()
    for n, layer, x, y, a, b, w, *angle in data["lines"] + data["arcs"]:
        if layer in layers and n:
            native[
                key(
                    n,
                    layers.index(layer) + 1,
                    *point(x, y),
                    *point(a, b),
                    w * scale,
                    angle[0] * cfg["angle_sign"] if angle else 0,
                )
            ] += 1
    for n, x, y, d, h, kind in data["vias"]:
        native[key(n, *point(x, y), d * scale, h * scale, kind)] += 1
    for n, net in record["routes"].items():
        for t in net["tracks"]:
            declared[key(n, t["layer"], *t["a"], *t["b"], t["width"], t.get("angle", 0))] += 1
        for v in net["vias"]:
            declared[key(n, *v["xy"], v["pad_mm"], v["drill_mm"], v["native_type"])] += 1
    if declared != native:
        raise ValueError("原生走线、圆弧或过孔与输入不符")
