"""读取原生元件锚点，保留客户端原始单位和层号供配准。"""

import json
import math

from m01 import query
from m02 import text_value
from m05_eda import check_session


READ_LAYOUT = """
const pcb = await eda.dmt_Pcb.getCurrentPcbInfo();
if (!pcb?.uuid || pcb.uuid !== __CLI__.args.uuid) throw new Error("目标 PCB 不匹配");
const items = await eda.pcb_PrimitiveComponent.getAll();
const placements = items.map(c => ({
    ref: c.getState_Designator(), x: c.getState_X(), y: c.getState_Y(),
    layer: c.getState_Layer(), rotation: c.getState_Rotation()
}));
const last = await eda.dmt_Pcb.getCurrentPcbInfo();
if (last?.uuid !== pcb.uuid) throw new Error("读取期间切换了 PCB");
return {uuid: pcb.uuid, placements};
"""


def positions(client, session, uuid):
    check_session(client, session, uuid)
    methods = [("DMT_Pcb", "getCurrentPcbInfo"), ("PCB_PrimitiveComponent", "getAll")]
    methods.extend(("IPCB_PrimitiveComponent", "getState_" + name)
                   for name in ("Designator", "X", "Y", "Layer", "Rotation"))
    for cls, method in methods:
        doc = query(client, "doc", "api", "--class-name", cls, "--method-name", method)
        if not doc.get("returns") or any(p.get("required") for p in doc["params"]):
            raise ValueError(f"需复核 {cls}.{method} 的本机签名")
    data = query(client, "invoke", "--session", session, "--timeout", "25000",
                 "--code", READ_LAYOUT, "--args", json.dumps({"uuid": uuid}))
    if data.get("uuid") != uuid or not data.get("placements"):
        raise ValueError("PCB 身份不符或元件数据为空")
    anchors = {}
    for row in data["placements"]:
        ref = row.get("ref")
        if not text_value(ref) or ref in anchors:
            raise ValueError("缺失或重复位号")
        values = [row[key] for key in ("x", "y", "layer", "rotation")]
        if not all(type(v) in (int, float) and math.isfinite(v) for v in values):
            raise ValueError(f"{ref} 坐标、层号或角度无效")
        anchors[ref] = values
    return anchors
