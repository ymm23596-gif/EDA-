"""对本次清零检查使用的 PCB 和原理图逐页取源指纹。"""

import hashlib
import json

from m01 import query
from controller import loads


def source_digest(raw):
    """只消除客户端每次导出重新生成的 DOCHEAD 字段，备份仍用原字节。"""
    if isinstance(raw, str):
        raw = raw.encode("utf8")
    line, sep, rest = raw.partition(b"\n")
    prefix = b'{"type":"DOCHEAD"}||'
    if line.startswith(prefix) and sep and rest.strip():
        text = line.rstrip(b"\r")
        if text.endswith(b"|"):
            header = loads(text[len(prefix):-1])
            if (isinstance(header,dict) and header.get("uuid") and header.get("docType")
                    and type(header.get("updateTime")) is int
                    and header.get("version")==str(header["updateTime"])
                    and isinstance(header.get("client"),str)):
                for key in ("client","version","updateTime"):
                    del header[key]
                raw = prefix + json.dumps(header,sort_keys=True,separators=(",",":")).encode() + b"|\n" + rest
    return hashlib.sha256(raw).hexdigest()


ACTIVE = """
const a=__CLI__.args;
async function guard(){
 const pcb=await eda.dmt_Pcb.getCurrentPcbInfo();
 const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
 if(!a.project || pcb?.parentProjectUuid!==a.project || pcb?.uuid!==a.uuid ||
    doc?.uuid!==a.uuid) throw Error("当前工程、板或活动文档不符");
}
await guard();
const source=await eda.sys_FileManager.getDocumentSource();
await guard();
if(typeof source!=="string" || !source.length) throw Error("无法取得 PCB 文档源");
return source;
"""


def active_source(client, session, project, uuid):
    """只通过官方 CLI 读取已经激活的目标板，不切换标签或打开工程文件。"""
    from m05_eda import check_session

    check_session(client, session, uuid)
    for cls, method in (
        ("DMT_Pcb", "getCurrentPcbInfo"),
        ("DMT_SelectControl", "getCurrentDocumentInfo"),
        ("SYS_FileManager", "getDocumentSource"),
    ):
        doc = query(client, "doc", "api", "--class-name", cls, "--method-name", method)
        if not doc.get("returns") or any(p["required"] for p in doc["params"]):
            raise ValueError("请复核文档源接口 " + cls + "." + method)
    source = query(
        client,
        "invoke",
        "--session",
        session,
        "--timeout",
        "25000",
        "--code",
        ACTIVE,
        "--args",
        json.dumps({"project": project, "uuid": uuid}),
    )
    if not isinstance(source, str) or not source.strip():
        raise ValueError("文档源为空")
    return source.encode("utf8")


SOURCE = """
const a=__CLI__.args, ctl=eda.dmt_EditorControl;
const current=async ()=>(await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid;
const original=await current();
if (!original || !a.allowed.includes(original)) throw Error("活动文档不属于本次检查");
async function activate(uuid){
 const tab=await ctl.openDocument(uuid);
 if(!tab) throw Error("打开图页失败");
 if(!await ctl.waitForDocumentReady(tab,8000)) throw Error("等待文档就绪超时");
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
        session, allowed = (pcb_session, [uuid]) if target == uuid else (sch_session, ids)
        if pcb_session == sch_session:
            # 单窗口中依次激活同板 PCB 与各图页，SOURCE 的 finally 会恢复原标签。
            allowed = [uuid, *ids]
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
        result[target] = source_digest(source)
    return result
