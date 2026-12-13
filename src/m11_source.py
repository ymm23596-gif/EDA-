"""对本次清零检查使用的 PCB 和原理图逐页取源指纹。"""

import hashlib
import json

from m01 import query

SOURCE = """
const a=__CLI__.args, ctl=eda.dmt_EditorControl;
const current=async ()=>(await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid;
const original=await current();
if (!original || !a.allowed.includes(original)) throw Error("活动文档不属于本次检查");
async function activate(uuid){
 const tab=await ctl.openDocument(uuid);
 if(!tab) throw Error("打开图页失败");
 await ctl.waitForDocumentReady(tab,8000);
 if(await current()!==uuid) throw Error("目标图页未就绪");
}
try {
 if(original!==a.uuid) await activate(a.uuid);
 const source=await eda.sys_FileManager.getDocumentSource();
 if(!source || await current()!==a.uuid) throw Error("文档源读取失败");
 return source;
} finally {
 if(await current()!==original) await activate(original);
}
"""


def sources(client, pcb_session, sch_session, uuid, pages):
    ids = [p["uuid"] for p in pages]
    if not ids or uuid in ids or len(set(ids)) != len(ids):
        raise ValueError("原理图页集合无效")
    result = {}
    for target in [uuid, *sorted(ids)]:
        session, allowed = (
            (pcb_session, [uuid]) if target == uuid else (sch_session, ids)
        )
        source = query(
            client,
            "invoke",
            "--session",
            session,
            "--timeout",
            "25000",
            "--code",
            SOURCE,
            "--args",
            json.dumps({"uuid": target, "allowed": allowed}),
        )
        result[target] = hashlib.sha256(source.encode("utf8")).hexdigest()
    return result
