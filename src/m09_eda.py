"""读取目标 PCB 的违规并将可唯一定位的丝印恢复到 M08 验收位置。"""

import hashlib
import json
import re

from m01 import query
from m05_eda import check_session

DRC_DETAIL = """
function drcDetails(rows) {
 if (!Array.isArray(rows)) throw Error("未收到 DRC 数组");
 const details=[];
 function visit(row) {
   if (!row || typeof row!=="object" || Array.isArray(row)) throw Error("DRC 条目异常");
   if (!("list" in row)) {
     if (!row.errorType && !row.ruleName && !row.rule) throw Error("未识别 DRC 详情");
     details.push(row);
     return;
   }
   if (!Array.isArray(row.list) || !row.list.length) throw Error("DRC 分组缺少明细");
   const start=details.length;
   row.list.forEach(visit);
   if ("count" in row && row.count!==details.length-start) throw Error("DRC 分组数量不符");
 }
 rows.forEach(visit);
 return details;
}
"""

GUARD = DRC_DETAIL + """
const a=__CLI__.args;
async function guard(){
 if ((await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid!==a.uuid) throw Error("PCB 已切换");
}
async function scan(){
 await guard();
 const rows=await eda.pcb_Drc.check(true,false,true);
 await guard();
 if(!Array.isArray(rows)) throw Error("未获得详细违规数组");
 return drcDetails(rows);
}
await guard();
"""
READ = (
    GUARD
    + """
const errors=await scan();
const items=(await eda.pcb_PrimitiveString.getAll()).map(p=>({
 id:p.getState_PrimitiveId(),layer:p.getState_Layer(),text:p.getState_Text(),
 xy:[p.getState_X(),p.getState_Y()],mirror:p.getState_Mirror(),locked:p.getState_PrimitiveLock()
}));
await guard();
return {errors,items};
"""
)
MOVE = (
    GUARD
    + """
const before=await scan();
const canonical=x=>JSON.stringify(x);
const same=(x,y)=>canonical(x)===canonical(y);
if (!same(before,a.errors)) throw Error("DRC 报告已变化");
async function read(){
 await guard();
 const p=await eda.pcb_PrimitiveString.get(a.id);
 if(!p || p.getState_Layer()!==a.layer || p.getState_Text()!==a.text ||
    p.getState_PrimitiveLock() || p.getState_Mirror()!==a.mirror) throw Error("目标文本不符");
 return [p.getState_X(),p.getState_Y()];
}
async function move(xy){
 await guard();
 await eda.pcb_PrimitiveString.modify(a.id,{x:xy[0],y:xy[1]});
 if(!same(await read(),xy)) throw Error("写入读回不一致");
}
if(!same(await read(),a.xy)) throw Error("位置已变化");
try {
 await move(a.target);
 const after=await scan();
 const remaining=before.map(canonical);
 let subset=true;
 for(const issue of after){
   const index=remaining.indexOf(canonical(issue));
   if(index<0){subset=false;break;}
   remaining.splice(index,1);
 }
 if(subset && remaining.includes(canonical(a.error)) && after.length<before.length)
    return {retained:true};
} catch(err){
 const pos=await read();
 if(same(pos,a.target)) await move(a.xy);
 else if(!same(pos,a.xy)) throw Error("坐标状态异常，需核对还原点");
 throw err;
}
await move(a.xy);
return {retained:false};
"""
)


def identifier(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def tokens(obj):
    if isinstance(obj, dict):
        return set().union(*(tokens(v) for v in obj.values()))
    if isinstance(obj, list):
        return set().union(*(tokens(v) for v in obj))
    return set(re.findall(r"[\w.-]+", str(obj)))


class Native:
    def __init__(self, client, session, s):
        self.client, self.session, self.s = client, session, s
        check_session(client, session, s["pcb_uuid"])

    def invoke(self, code, args):
        return query(
            self.client,
            "invoke",
            "--session",
            self.session,
            "--timeout",
            "25000",
            "--code",
            code,
            "--args",
            json.dumps(dict(args, uuid=self.s["pcb_uuid"])),
        )

    def scan(self):
        data = self.invoke(READ, {})
        self.errors = data["errors"]
        self.items = data["items"]
        if not isinstance(self.errors, list) or not isinstance(self.items, list):
            raise TypeError("详细 DRC 或丝印清单无效")
        return self.errors

    def repair(self, error):
        hits = []
        for t in self.s["silk"]:
            row = t.get("native")
            if not row:
                continue
            items = [
                p for p in self.items if [p["layer"], p["text"], p["mirror"]] == [row[0], row[1], row[6]]
            ]
            if len(items) != 1:
                continue
            item = items[0]
            if item["id"] in tokens(error) and not item["locked"] and item["xy"] != row[2:4]:
                hits.append((item, row[2:4]))
        if len(hits) != 1:
            return None
        item, target = hits[0]
        outcome = self.invoke(MOVE, dict(item, target=target, error=error, errors=self.errors))
        if outcome.get("retained") is True:
            return {
                "type": "丝印位置偏移",
                "location": item["text"],
                "cause": "丝印偏离已验收位置",
                "before": item["xy"],
                "after": target,
            }
        return None
