"""S11 只修改已验证的现有原生数值字段。先预览，再对同一 PCB 写入并验证。"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import hashlib
import subprocess
from tempfile import TemporaryDirectory

import m01
from m02 import read_json, ROOT
from m05_eda import readback
from m10 import digest, file_digest
from m11_source import active_source, source_digest
from m13_runtime import write_session
from s11 import local, need, positive

CLIENT = "lceda-pro"
UNITS = {"decouple_mm": "mm", "diff_ohm": "ohm", "thermal_vias": "count"}
# Use the current configuration object as the base. Never synthesize native keys.
WRITE = """
const pcb=eda.dmt_Pcb, drc=eda.pcb_Drc;
const guard=async()=>{
 const board=await pcb.getCurrentPcbInfo();
 const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
 if(doc?.uuid!==a.uuid || board?.uuid!==a.uuid || board.parentProjectUuid!==a.project) throw Error("PCB 身份改变");
};
const normalize=o=>Array.isArray(o)?o.map(normalize):o && typeof o==="object"?
 Object.fromEntries(Object.keys(o).sort().map(k=>[k,normalize(o[k])])):o;
const equal=(x,y)=>JSON.stringify(normalize(x))===JSON.stringify(normalize(y));
const check=async expected=>{
 await guard();
 const now=await drc.getCurrentRuleConfiguration();
 if(!equal(now,expected)) throw Error("原生规则已变化");
};
await check(a.before);
const put=async target=>{
 await guard();
 if(await drc.overwriteCurrentRuleConfiguration(target.config)!==true) throw Error("规则写入失败");
 await check(target);
 await guard();
 if(await eda.pcb_Document.save()!==true) throw Error("保存失败");
 await check(target);
};
try {
 await put(a.after);
 const passed=await drc.check(true,false,false);
 await check(a.after);
 if(typeof passed!=="boolean") throw Error("缺 DRC 结果");
 return {saved:true,passed};
} catch(e) {
 await guard();
 const now=await drc.getCurrentRuleConfiguration();
 if(equal(now,a.after)) await put(a.before);
 else if(!equal(now,a.before)) throw Error("规则状态不明，停止覆盖并核对备份");
 return {saved:false,reason:String(e)};
}
"""


def target(libraries, config, mappings):
    result = deepcopy(config)
    expected = {(code,k) for code,lib in libraries.items() for k in lib["rules"]}
    need(expected and isinstance(mappings,list) and len(mappings) == len(expected)
         and {(m["code"],m["key"]) for m in mappings} == expected, "每项约束均须对应原生规则")
    used = {}
    for row in mappings:
        code,key = row["code"],row["key"]
        path = row["path"]
        need(isinstance(path,list) and path and all(type(p) is int and p>=0 or
             isinstance(p,str) and p and p not in ("__proto__","prototype","constructor") for p in path),
             "原生路径无效")
        need(row["unit"] == UNITS[key] and row["scope"].strip() and row["drc_evidence"].strip(),
             "需要同单位、适用对象和原生 DRC 触发验证依据")
        node = result
        for p in path[:-1]:
            node = node[p]
        old = node[path[-1]]
        need(type(old) in (float,int), "未找到已验证的原生数值规则")
        value = positive(libraries[code]["rules"][key])
        need(used.setdefault(tuple(path),value) == value, "多个器件的原生规则冲突")
        node[path[-1]] = int(value) if key == "thermal_vias" else value
    return result


def verify(sch, uuid, receipt, snapshot):
    need(receipt and snapshot, "缺规则写回回执，请核实原生字段及 DRC 覆盖范围")
    actual = snapshot["readback"]
    libraries = sch["handoff"]["S11"]
    need(receipt["pcb_uuid"] == uuid == actual["uuid"] and receipt["fingerprint"] == sch["fingerprint"]
         and receipt["libraries"] == digest(libraries) and receipt["kind"] == sch["data_kind"]
         and receipt["verified"] is True and receipt["rules"] == digest(actual["rules"])
         and receipt["net_rules"] == digest(actual["netRules"]), "原生配置、网络作用域或工程版本已变更")
    config = actual["rules"]["config"]
    need(target(libraries, config, receipt["mappings"]) == config, "约束值未生效")


def signatures():
    for cls,method,names in (("PCB_Drc","overwriteCurrentRuleConfiguration",["ruleConfiguration"]),
                             ("PCB_Document","save",[]),
                             ("PCB_Drc","check",["strict","userInterface","includeVerboseError"])):
        doc = m01.query(CLIENT,"doc","api","--class-name",cls,"--method-name",method)
        need([p["name"] for p in doc["params"]] == names and doc["returns"]["type"] == "boolean",
             cls+"."+method+" 签名不符")


def invoke(directory, session, args):
    with TemporaryDirectory(dir=directory) as temp:
        f = Path(temp)/"rules.js"
        f.write_text("const a="+json.dumps(args,allow_nan=False)+";\n"+WRITE,encoding="utf8")
        return m01.query(CLIENT,"invoke","--session",session,"--timeout","25000","--code-file",str(f))


def process(state, request, session, approval=None, *, folder=None):
    directory = folder or ROOT/".eda-master/local/s11"
    sch = state["schematic"]
    libraries = sch["handoff"]["S11"]
    uuid, project = request["pcb_uuid"],request["project_uuid"]
    need(sch["data_kind"]=="project" and sch["review_ready"] is True and state["requirements_baseline"]
         and sch["handoff"]["proposal_id"] == state["selection"]["confirmed_id"]
         and request["fingerprint"] == sch["fingerprint"] and project.strip() and uuid.strip(),
         "需 M04 同版工程及确认的选型")
    def snapshot():
        return active_source(CLIENT,session,project,uuid)
    signatures()
    before = readback(CLIENT,session,uuid)["readback"]
    rules = before["rules"]
    config = target(libraries,rules["config"],request["mappings"])
    after = dict(rules,config=config)
    raw = snapshot()
    original = source_digest(raw)
    token = digest([state,request,session,before,original,file_digest(Path(__file__))])
    if not approval:
        return {"approval":token,"target":uuid,"changes":request["mappings"],
                "limits":{k:v["rules"] for k,v in libraries.items()},"changed":after!=rules}
    need(approval==token, "确认过期，请重新预览")
    backup = directory/token
    backup.mkdir(parents=True,exist_ok=False)
    (backup/"before.source").write_bytes(raw)
    (backup/"before.json").write_text(json.dumps(before,ensure_ascii=False),encoding="utf8")
    need(hashlib.sha256(raw).hexdigest()==file_digest(backup/"before.source") and original==source_digest(snapshot()), "备份期间工程变更")
    payload = dict(uuid=uuid,project=project,before=rules,after=after)
    try:
        result = invoke(backup,session,payload)
        need(result.get("saved") is True and type(result.get("passed")) is bool,
             "编辑器未确认保存，"+str(result.get("reason","回读缺失")))
        updated = snapshot()
        need(after==rules or source_digest(updated)!=original, "原生文档源未更新")
        read = readback(CLIENT,session,uuid)
        need(read["readback"] == dict(before,rules=after), "完整回读不符")
        need(source_digest(updated)==source_digest(snapshot()),"回读期间文档源有变化")
        receipt = dict(kind="project",fingerprint=sch["fingerprint"],pcb_uuid=uuid,
                       libraries=digest(libraries),rules=digest(read["readback"]["rules"]),
                       net_rules=digest(read["readback"]["netRules"]),
                       mappings=request["mappings"],verified=True,drc_passed=result["passed"],
                       source_sha256=source_digest(updated))
        verify(sch,uuid,receipt,read)
        (backup/"receipt.json").write_text(json.dumps(receipt,ensure_ascii=False),encoding="utf8")
        return receipt
    except Exception as exc:
        try:
            now = readback(CLIENT,session,uuid)["readback"]
            if after!=rules and now == dict(before,rules=after):
                undo = invoke(backup,session,dict(payload,before=after,after=rules))
                need(undo.get("saved") is True,"回滚保存失败")
            need(readback(CLIENT,session,uuid)["readback"]==before and source_digest(snapshot())==original,
                 "备份与当前状态不一致")
        except Exception as restore:
            raise ValueError(f"S11 停止，回滚待人工核实，备份 {backup.name}。{restore}") from exc
        raise ValueError(f"S11 已核对恢复原规则。{exc}") from exc


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("request")
    p.add_argument("--session",required=True)
    p.add_argument("--approve")
    args = p.parse_args()
    with write_session():
        state = read_json(ROOT/".eda-master/state.json")
        result = process(state,read_json(local(args.request,"project")),args.session,args.approve)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError,KeyError,IndexError,AttributeError,TypeError,OSError,subprocess.SubprocessError) as exc:
        raise SystemExit(f"S11 暂停，按规则接力单核实。{exc}") from exc
