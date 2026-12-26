"""对本次清零检查使用的 PCB 和原理图逐页取源指纹。"""

import hashlib
import json

from controller import loads
from m01 import query


def source_digest(raw):
    """只消除客户端每次导出重新生成的 DOCHEAD 字段，备份仍用原字节。"""
    if isinstance(raw, str):
        raw = raw.encode("utf8")
    line, sep, rest = raw.partition(b"\n")
    prefix = b'{"type":"DOCHEAD"}||'
    if line.startswith(prefix) and sep and rest.strip():
        text = line.rstrip(b"\r")
        if text.endswith(b"|"):
            header = loads(text[len(prefix) : -1])
            if (
                isinstance(header, dict)
                and header.get("uuid")
                and header.get("docType")
                and type(header.get("updateTime")) is int
                and header.get("version") == str(header["updateTime"])
                and isinstance(header.get("client"), str)
            ):
                for key in ("client", "version", "updateTime"):
                    del header[key]
                raw = (
                    prefix
                    + json.dumps(header, sort_keys=True, separators=(",", ":")).encode()
                    + b"|\n"
                    + rest
                )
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
    source = transfer(client, session, ACTIVE, project=project, uuid=uuid)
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


# 安全余量覆盖 JSON 外层和转义，只有超过阈值才使用临时文件。
TRANSFER = """
async function transmit(source) {
 if (typeof source!=="string" || !source.length) throw Error("文档源为空");
 // Windows CLI 长文本跨块时可能把一个中文字拆为替换符。
 if (source.length<8192 || (!/[^\\x00-\\x7F]/.test(source) && new Blob([JSON.stringify(source)]).size<6291456)) return source;
 const fs=eda.sys_FileSystem, target=__CLI__.args.transfer;
 if(!target||await fs.existsPathInFileSystem(target))throw Error("临时目标无效");
 const blob=new Blob([source],{type:"text/plain"});
 if(!await fs.saveFileToFileSystem(target,blob))throw Error("文档传输失败");
 return {bytes:blob.size,doc:__CLI__.args.uuid};
}
"""


def net_source(kind):
    """网表读取前后都核对活动画布，复用独占临时文件交接。"""
    if kind == "pcb":
        current = "eda.dmt_Pcb.getCurrentPcbInfo()"
        api = "pcb_Net"
    elif kind == "sch":
        current = "eda.dmt_SelectControl.getCurrentDocumentInfo()"
        api = "sch_Netlist"
    else:
        raise ValueError("不支持的网表来源")
    return f"""
const current=async ()=>(await {current})?.uuid;
if(await current()!==__CLI__.args.uuid)throw Error("文档不符");
const source=await eda.{api}.getNetlist("Protel2");
if(await current()!==__CLI__.args.uuid)throw Error("图页切换");
return source;
"""


def transfer(client, session, script, **args):
    """大文档在仓库独占的临时目录内交接。只接受指定 UUID 的完整读回。"""
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from m01 import ROOT
    from review_copy import plain, workspace

    is_net = script in (net_source("pcb"), net_source("sch"))
    if (not is_net and script not in (SOURCE, ACTIVE)) or not args.get("uuid"):
        raise ValueError("无效的文档取源请求")
    with TemporaryDirectory(prefix="readback-", dir=workspace(ROOT)) as tmp:
        path = Path(tmp) / "source.txt"
        code = TRANSFER + script.replace(
            "return source;", "return await transmit(source);"
        )
        value = query(
            client,
            "invoke",
            "--session",
            session,
            "--timeout",
            "25000",
            "--code",
            code,
            "--args",
            json.dumps(dict(args, transfer=path.as_posix()), ensure_ascii=False),
        )
        if isinstance(value, str):
            if "\ufffd" in value:
                raise ValueError("CLI 回读含替换字符")
            if not value.strip():
                raise ValueError("文档源为空")
            return value
        if (
            not isinstance(value, dict)
            or value.get("doc") != args["uuid"]
            or type(value.get("bytes")) is not int
            or value["bytes"] <= 0
            or not path.is_file()
        ):
            raise ValueError("文档传输回执无效")
        stat = plain(path)
        if stat.st_nlink != 1 or stat.st_size != value["bytes"]:
            raise ValueError("文档传输长度不符")
        raw = path.read_bytes()
        if len(raw) != value["bytes"]:
            raise ValueError("文档读取不完整")
        if is_net:
            text = raw.decode("utf8")
            if not text.strip() or "\ufffd" in text:
                raise ValueError("网表为空或含替换字符")
            return text
        line = raw.split(b"\n", 1)[0].rstrip(b"\r")
        prefix = b'{"type":"DOCHEAD"}||'
        if not line.startswith(prefix) or not line.endswith(b"|"):
            raise ValueError("缺少文档头")
        doc = loads(line[len(prefix) : -1])
        if not isinstance(doc, dict) or doc.get("uuid") != args["uuid"]:
            raise ValueError("返回了其他文档")
        return raw.decode("utf8")


def sources(client, pcb_session, sch_session, uuid, pages):
    ids = [p["uuid"] for p in pages]
    if not ids or uuid in ids or len(set(ids)) != len(ids):
        raise ValueError("原理图页集合无效")
    result = {}
    for target in [uuid, *sorted(ids)]:
        session, allowed = (
            (pcb_session, [uuid]) if target == uuid else (sch_session, ids)
        )
        if pcb_session == sch_session:
            # 单窗口中依次激活同板 PCB 与各图页，SOURCE 的 finally 会恢复原标签。
            allowed = [uuid, *ids]
        source = transfer(client, session, SOURCE, uuid=target, allowed=allowed)
        result[target] = source_digest(source)
    return result
