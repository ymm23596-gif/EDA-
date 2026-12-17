"""嘉立创 PCB 制造资料适配，输出标准 CSV 并核验原生包结构。"""

import base64
import csv
import io
import json
import re
from pathlib import PurePosixPath
from zipfile import ZipFile

from m01 import query

METHODS = {
    "bom": ("getBomFile", ["Bom", "csv"], "Bom.csv"),
    "gerber": ("getGerberFile", ["Gerber", False, "mm"], "Gerber.zip"),
    "position": ("getPickAndPlaceFile", ["Position", "csv", "mm"], "Position.csv"),
    "assembly": ("getPdfFile", None, "Assembly.pdf"),
}
READ = """
const a=__CLI__.args;
async function check(){
 if ((await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid!==a.uuid) throw Error("PCB 已切换");
}
await check();
const file=await eda.pcb_ManufactureData[a.method](...a.params);
if (!file || !file.size) throw Error("未取得导出文件");
let netlist=null,reason=null;
if(a.withNetlist) {
 await check();
 try {
  netlist=await eda.pcb_Net.getNetlist("Protel2");
  if(typeof netlist!=="string" || !netlist.trim()) reason="网表为空";
 } catch (e) {reason="网表读取失败："+String(e.message||e).slice(0,180);}
}
const bytes=new Uint8Array(await file.arrayBuffer());
let blocks=[];
for(let i=0;i<bytes.length;i+=24576) blocks.push(btoa(String.fromCharCode(...bytes.subarray(i,i+24576))));
await check();
return {data:blocks.join(""),size:bytes.length,netlist,reason};
"""


def assembly_selection(pages):
    if not isinstance(pages,list) or not pages:
        raise ValueError("缺少装配页选项")
    selected=[]
    seen=set()
    for entry in pages:
        if not isinstance(entry, dict) or type(entry.get("checked")) is not bool:
            raise ValueError("装配页勾选状态无效")
        title=entry.get("name")
        if not isinstance(title,str) or not title.strip() or title in seen:
            raise ValueError("装配页名称为空或重复")
        seen.add(title)
        if entry["checked"]:
            selected.append(title)
    if not selected:
        raise ValueError("没有勾选装配页")
    return selected


def selected_pdf(data,titles):
    """4.1.128 可能额外输出 BOM、位号或钻孔页。以原生书签定位，禁止猜页序。"""
    from pypdf import PdfReader,PdfWriter
    from pypdf.errors import PyPdfError
    try:
        def indexed(payload):
            pdf=PdfReader(io.BytesIO(payload))
            indices={}
            for entry in pdf.outline:
                if isinstance(entry,list) or entry.title in indices:
                    raise ValueError("装配 PDF 书签层次或名称不明确")
                indices[entry.title]=pdf.get_destination_page_number(entry)
            if (len(indices)!=len(pdf.pages) or set(indices.values())!=set(range(len(pdf.pages)))
                    or not set(titles)<=indices.keys()):
                raise ValueError("装配 PDF 缺页或无法通过书签确定所选页")
            return pdf,indices
        source,indices=indexed(data)
        if len(titles)==len(indices) and all(indices[t]==i for i,t in enumerate(titles)):
            return data
        result=PdfWriter()
        for i,title in enumerate(titles):
            result.add_page(source.pages[indices[title]])
            result.add_outline_item(title,i)
        stream=io.BytesIO()
        result.write(stream)
        output=stream.getvalue()
        _,order=indexed(output)
        if order!={title:i for i,title in enumerate(titles)}:
            raise ValueError("装配图回读未通过")
        return output
    except PyPdfError as exc:
        raise ValueError("装配图 PDF 无法读取") from exc


def native_file(session, uuid, key, record, *, capture=None):
    method, params, _ = METHODS[key]
    signature = query(
        "lceda-pro",
        "doc",
        "api",
        "--class-name",
        "PCB_ManufactureData",
        "--method-name",
        method,
    )
    if "File" not in signature["returns"]["type"]:
        raise ValueError("制造资料接口签名已变化")
    if key == "assembly":
        pages = record.get("assembly_pages")
        if not isinstance(pages, list) or not pages:
            raise ValueError(
                "请在 PCB 导出 PDF 界面确认顶底装配页，将 graphPageConfig 填入 assembly_pages"
            )
        titles = assembly_selection(pages)
        params = [
            "Assembly",
            "paged",
            {"displayAttributesAsMenu": False, "showOutlineOnly": False},
            {"show": False},
            pages,
        ]
    together = capture is not None and key == "bom"
    if together:
        try:
            doc = query("lceda-pro","doc","api","--class-name","PCB_Net","--method-name","getNetlist")
            if doc["returns"]["type"]!="string" or doc["params"][0]["enumValues"]["PROTEL2"]!="Protel2":
                raise ValueError("网表格式发生变化")
        except Exception as exc:
            capture["reason"]="无法确认 Protel2 网表接口 · "+type(exc).__name__
            together=False
    reply = query(
        "lceda-pro",
        "invoke",
        "--session",
        session,
        "--timeout",
        "25000",
        "--code",
        READ,
        "--args",
        json.dumps({"uuid": uuid, "method": method, "params": params, "withNetlist": together}),
    )
    data = base64.b64decode(reply["data"], validate=True)
    if len(data) != reply["size"]:
        raise ValueError("CLI 导出长度不符")
    if together:
        capture.update(netlist=reply.get("netlist"),reason=reply.get("reason"))
    if key=="assembly":
        return selected_pdf(data,titles)
    return data


def csv_bytes(rows):
    out = io.StringIO(newline="")
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue().encode("utf-8-sig")


def checked_data(key, data):
    if key in ("bom", "position"):
        from parts_table import records
        return csv_bytes(records(data))
    if key == "assembly" and (
        not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]
    ):
        raise ValueError("装配图未取得有效 PDF")
    if key == "gerber":
        with ZipFile(io.BytesIO(data)) as z:
            paths = set()
            members = []
            for f in z.infolist():
                path = PurePosixPath(f.filename)
                key = path.as_posix().casefold()
                if (path.is_absolute() or ".." in path.parts or not path.parts
                        or (f.filename != "PCB下单必读.txt" and not re.fullmatch(r"[A-Za-z0-9_./+-]+", f.filename))
                        or key in paths or f.flag_bits & 1 or (f.external_attr >> 16) & 0o170000 == 0o120000):
                    raise ValueError("制造包路径不安全、重名或无法直接读取")
                paths.add(key)
                if not f.is_dir():
                    members.append(f)
            gerber, drill = set(), set()
            for f in members:
                # ZipFile.read 校验 CRC。注释中的标识不计入格式判定。
                raw = z.read(f)
                if f.filename == "PCB下单必读.txt":
                    continue
                g = re.sub(rb"G0?4[^*]*\*", b"", raw)
                if (re.search(rb"%FS[^*%]+\*%", g) and re.search(rb"%MO(?:MM|IN)\*%", g)
                        and g.rstrip().endswith(b"M02*")):
                    gerber.add(f.filename)
                d = re.sub(rb";[^\r\n]*", b"", raw).replace(b"\r", b"\n")
                if (re.search(rb"(?m)^[ \t]*M48[ \t]*$", d)
                        and re.search(rb"(?m)^[ \t]*(?:METRIC|INCH)\b", d)
                        and re.search(rb"(?m)^[ \t]*M30[ \t]*$", d)):
                    drill.add(f.filename)
            if not gerber or not drill or gerber & drill:
                raise ValueError("须分别提供可识别的 RS-274X 和 Excellon 文件")
    return data
