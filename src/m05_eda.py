"""只读获取已关联 PCB 的叠层、规则和网表。"""

import hashlib
import json

from m01 import query
from m02 import text_value


READBACK = """
const first = await eda.dmt_Pcb.getCurrentPcbInfo();
if (!first?.uuid || first.uuid !== __CLI__.args.uuid) throw new Error("当前 PCB 不匹配");
const stack = await eda.pcb_Layer.getStackup();
const rules = await eda.pcb_Drc.getCurrentRuleConfiguration();
const netRules = await eda.pcb_Drc.getNetRules();
const netlist = await eda.pcb_Net.getNetlist();
const last = await eda.dmt_Pcb.getCurrentPcbInfo();
if (first.uuid !== last?.uuid) throw new Error("读取期间发生切板");
return {uuid:first.uuid, stack, rules, netRules, netlist};
"""


def check_session(client, session, uuid):
    if not text_value(uuid):
        raise ValueError("缺少目标 PCB UUID")
    from m01 import require_session
    require_session(query, client, session)


def readback(client, session, uuid):
    check_session(client, session, uuid)
    for cls, method in (("DMT_Pcb", "getCurrentPcbInfo"), ("PCB_Layer", "getStackup"),
                        ("PCB_Drc", "getCurrentRuleConfiguration"), ("PCB_Drc", "getNetRules"),
                        ("PCB_Net", "getNetlist")):
        doc = query(client, "doc", "api", "--class-name", cls, "--method-name", method)
        if not doc.get("returns") or any(p.get("required") for p in doc["params"]):
            raise ValueError(f"当前版本需重新核对 {cls}.{method} 签名")
    data = query(client, "invoke", "--session", session, "--timeout", "25000",
                 "--code", READBACK, "--args", json.dumps({"uuid": uuid}))
    if (data.get("uuid") != uuid or not text_value(data.get("netlist"))
            or not data.get("stack") or not data.get("rules") or not isinstance(data.get("netRules"), list)):
        raise ValueError("PCB 身份不符或回读数据为空")
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return {"sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(), "readback": data}
