"""S12 同源三变体。模拟器检查局部网表与走线，M09 独立运行既有检查器。"""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0,str(ROOT/"src"))
from m02 import read_json
from m10 import digest
import m09
import m11
import m14_eda
import s12

JS = """
const input=JSON.parse(require("fs").readFileSync(0,"utf8"));
const a={ops:input.ops,uuid:"mock"};
const lines=input.lines;
function wrap(row) {
 return {
  getState_PrimitiveId:()=>lines.indexOf(row),getState_PrimitiveLock:()=>input.locked,
  getState_Net:()=>row[0],getState_Layer:()=>row[1],getState_StartX:()=>row[2],
  getState_StartY:()=>row[3],getState_EndX:()=>row[4],getState_EndY:()=>row[5],
  getState_LineWidth:()=>row[6]
 };
}
const eda={dmt_Pcb:{getCurrentPcbInfo:async()=>({uuid:"mock"})},pcb_PrimitiveLine:{
 getAll:async()=>lines.map(wrap),get:async i=>wrap(lines[i]),
 modify:async (i,p)=>{lines[i].splice(2,4,p.startX,p.startY,p.endX,p.endY);},
 create:async (...p)=>{lines.push(p);return wrap(p);}
}};
(async()=>{
SCRIPT
})().then(n=>console.log(JSON.stringify({n,lines}))).catch(e=>console.log(JSON.stringify({error:String(e),lines})));
"""


def native(node, locked=False):
    from m07_eda import verify_geometry
    def lines(routes):
        return [[n,1,*t["a"],*t["b"],t["width"]] for n,r in routes.items() for t in r["tracks"]]
    cfg = dict(layer_ids=[1,2],mm_per_unit=1,origin=[0,0],y_sign=1,angle_sign=1,ref="sim")
    source = {"stack":{"layers":[{},{}]},"S12":node}
    data = {"registration":cfg,"routes":node["routes"]}
    old = {"data":{"lines":lines(node["original_routes"]),"arcs":[],"vias":[]}}
    editor = SimpleNamespace(args=SimpleNamespace(client="mock",session="mock"))
    with patch("m07_eda.snapshot",return_value=old), patch("m01.query",return_value={
            "params":[{"required":False}]*8,"returns":{"type":"mock"}}):
        ops = m14_eda.operations(editor,"wires",data,{"handoff":{"M07":source}})
    assert [op["kind"] for op in ops] == ["reconnect","line"]
    program = JS.replace("SCRIPT",m14_eda.GUARD+m14_eda.WRITE)
    payload = dict(lines=old["data"]["lines"],ops=ops,locked=locked)
    result = json.loads(subprocess.check_output(["node","-e",program],input=json.dumps(payload),
                                                timeout=15,encoding="utf8"))
    if locked:
        assert "error" in result and result["lines"]==payload["lines"]
        return
    assert result["n"]==len(ops)
    verify_geometry({"data":dict(old["data"],lines=result["lines"])},source,data)


def regression(node):
    state = m11.fixture()
    fin = state["finishing"]
    record = read_json(next(CASE.parent.glob("case-09-*/review.json")))
    # 合成回归另查变体局部脚号与铜线端点，不能据此证明原生板通过。
    erc = []
    for row in node["pin_map"]:
        ref, pin, net = row["ref"],row["new"],row["net"]
        if node["pin_nets"][ref][pin]!=net or not any(
                row["new_xy"] in (t["a"],t["b"]) for t in node["routes"][net]["tracks"]):
            erc.append(row["role"])
    assert not erc
    engine = m09.Fixture(fin["handoff"]["M09"],record["model"])
    result = m09.assess(fin,record,engine,erc)
    assert result["review_ready"] and result["rounds"][-1]==[]
    result["handoff"]["M11"]={"sources":{"schematic":digest(node["pin_nets"]),"pcb":digest(node["routes"])}}
    state.update(requirements_baseline=node["requirements_baseline"],drc_review=result,
                 schematic=dict(review_ready=True,revision=node["version"],fingerprint=digest(node["parts"]),
                                data_kind="fixture",erc=dict(errors=len(erc),violations=erc),
                                handoff={"pin_nets":node["pin_nets"],"S12":node}),
                 routing=dict(data_kind="fixture",review_ready=True,metrics=dict(coverage_pct=100,via_count=0),
                              routing_digest=digest(node["routes"]),
                              handoff={"M08":{"routes":node["routes"],"pcb_uuid":result["pcb_uuid"]}}))
    result["handoff"]["S12"]=s12.stamp(state,result,node)
    return state


def run():
    req = read_json(CASE/"request.json")
    untouched = deepcopy(req)
    nodes = s12.family(req)
    assert req==untouched and set(nodes)=={"lean","local","temp"}
    blocked = []
    def reject(label,func):
        try:
            func()
        except ValueError:
            blocked.append(label)
        else:
            raise AssertionError(label)

    states, manifests = [],[]
    drawing0 = read_json(CASE/"drawing.json")
    routing0 = read_json(CASE/"routing.json")
    reject("旧版走线变化",lambda:s12.materialize(nodes["lean"],req["base"],drawing0,dict(routing0,routes={})))
    no_price = deepcopy(req)
    no_price.update(cost_authorized=False,variants=req["variants"][1:])
    assert "unit_cny" not in json.dumps(s12.family(no_price))
    reject("未授权目标压缩",lambda:s12.family(dict(req,cost_authorized=False)))
    with TemporaryDirectory(dir=CASE) as temp:
        for key,node in nodes.items():
            sch,pcb = s12.materialize(node,req["base"],drawing0,routing0)
            assert sch["pages"][0]["components"][0]["pins"]["4"]["net"]=="OUT"
            assert sch["s12_id"]==pcb["s12_id"]==node["id"] and pcb["routes"]==node["routes"]
            assert "visual" not in sch and "review" not in pcb and "readback_sha256" not in pcb
            assert sch["proposal_id"] is None and pcb["layout_digest"] is None
            assert sch["major_change"] and sch["previous_revision"]==node["parent"]
            assert drawing0==read_json(CASE/"drawing.json") and routing0==read_json(CASE/"routing.json")
            assert node["status"]=="参数等同验证" and node["pin_nets"]["U1"]["4"]=="OUT"
            assert node["comparisons"]["U1"]["Bad"] and len(node["changes"])==1
            assert all(node["routes"][net]==req["base"]["routes"][net] for net in ("GND","FB","VIN"))
            assert len(node["calculations"])==3 and node["calculations"][2]["actual"]<=.4
            assert all(r["formula"] and r["rationale"] and r["basis"] for r in node["calculations"])
            native(node)
            p = dict(data_kind="fixture",s12=dict(file=(CASE/"request.json").relative_to(ROOT).as_posix(),
                                                  variant=key,id=node["id"]),parts=[])
            for code,count in Counter(x["code"] for x in node["parts"].values()).items():
                part = req["catalog"][code]
                p["parts"].append(dict(code=code,quantity=count,mpn=part["mpn"],package=part["package"],
                                  pins={"datasheet":{n:t["name"] for n,t in part.get("pins",{}).items()}}))
            ctx = dict(cost_saving_mode=True,requirements_baseline=req["requirements_baseline"])
            assert s12.select(p,ctx)==node
            if key=="lean":
                reject("失效审批",lambda:s12.select(dict(p,s12=dict(p["s12"],id="wrong")),ctx))
                reject("跨任务授权",lambda:s12.select(p,dict(ctx,cost_saving_mode=False)))
            items = {}
            for ref,part in node["parts"].items():
                item = dict(part,pins={n:{"net":v} for n,v in node["pin_nets"][ref].items()})
                if "unit" in part:
                    item["resistance" if part["unit"]=="ohm" else "capacitance"]=f"{part['value']:g}{part['unit']}"
                items[ref]=item
            drawing = dict(revision=node["version"],board=node["board"],project=node["project"])
            s12.schematic(node,drawing,items)
            items["U1"]["pins"]["4"]["net"]="GND"
            reject(key+"错脚",lambda:s12.schematic(node,drawing,items))
            state = regression(node)
            states.append(state)
            record = read_json(next(CASE.parent.glob("case-11-*/request.json")))
            record.update(version=node["version"],s12_id=node["id"],selections=["report"])
            record["firmware_contract"]["compatibility"][0]["hardware"]=node["version"]
            manifest = m11.publish(state,record,Path(temp),"fixture",None,lambda:None,record["fixture_timestamp"])
            folder = ROOT/manifest["folder"]
            m11.verify(folder,manifest,state)
            assert folder.parent.name==key and manifest["S12"]["id"]==node["id"]
            manifests.append((folder,manifest))
        reject("跨版本交付",lambda:m11.verify(*manifests[0],states[1]))
        folder,manifest = manifests[0]
        foreign = (manifests[1][0]/manifests[1][1]["files"][0]["name"]).read_bytes()
        (folder/manifest["files"][0]["name"]).write_bytes(foreign)
        reject("替换交付文件",lambda:m11.verify(folder,manifest,states[0]))

    native(nodes["lean"],True)
    for label,mutate in [
        ("候选不合格",lambda r:r["variants"][0]["replace"].update(U1="Bad")),
        ("来源不符",lambda r:r["catalog"]["Local"].update(origin="XX")),
        ("温区不足",lambda r:r["catalog"]["R10000"].update(temp_c=[-20,85])),
        ("认证缺失",lambda r:r["catalog"]["Temp"].update(certifications=[])),
        ("重映射歧义",lambda r:r["catalog"]["Lean"]["pins"]["3"].update(role="GND")),
        ("外围缺项",lambda r:r["variants"][1]["recalculate"].pop()),
        ("驱动超限",lambda r:r["variants"][0]["recalculate"][2].update(target=1)),
        ("重布越界",lambda r:r["base"].update(region=[8,4,9,5])),
        ("锁定网络",lambda r:r["base"]["locked_nets"].append("OUT")),
        ("禁布区冲突",lambda r:r["base"]["keepouts"].append([10,1,11,8])),
        ("重复发布版本",lambda r:r["variants"][1].update(version="v1.1")),
    ]:
        bad=deepcopy(req)
        mutate(bad)
        reject(label,lambda:s12.family(bad))
    layout = dict(outline=[],holes=[],native_positions={})
    reject("板框改变",lambda:s12.layout(nodes["lean"],layout))
    reject("缺独立回归",lambda:s12.compare_runs(nodes,states[:-1]))
    reject("回归复用",lambda:s12.compare_runs(nodes,[states[0],states[0],states[2]]))
    for kind in ("erc","drc"):
        bad=deepcopy(states[0])
        if kind=="erc":
            bad["schematic"]["erc"]["errors"]=1
        else:
            bad["drc_review"]["drc_count"]=1
        reject(kind+"非零",lambda:s12.release(bad))
    rows=s12.compare_runs(nodes,states)
    return {"scope":"合成局部网表与模拟 M09、编辑器和 M11，未进行实板验证",
            "regression":rows,"blocked":blocked,"report":s12.report(nodes,rows)}


if __name__=="__main__":
    print(json.dumps(run(),ensure_ascii=False,indent=2))
