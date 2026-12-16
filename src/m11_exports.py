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
    return data


def csv_bytes(rows):
    out = io.StringIO(newline="")
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue().encode("utf-8-sig")


def checked_data(key, data):
    if key in ("bom", "position"):
        table = (
            data.decode("utf-16")
            if data.startswith(b"\xff\xfe")
            else data.decode("utf-8-sig")
        )
        rows = list(
            csv.reader(
                io.StringIO(table),
                delimiter="\t" if "\t" in table.splitlines()[0] else ",",
            )
        )
        if (
            len(rows) < 2
            or len(rows[0]) < 2
            or any(len(row) != len(rows[0]) for row in rows)
        ):
            raise ValueError("表格缺少列或记录")
        return csv_bytes(rows)
    if key == "assembly" and (
        not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]
    ):
        raise ValueError("装配图未取得有效 PDF")
    if key == "gerber":
        with ZipFile(io.BytesIO(data)) as z:
            if z.testzip() is not None:
                raise ValueError("损坏的制造包")
            gerber = drill = False
            for f in z.infolist():
                path = PurePosixPath(f.filename)
                if (
                    path.is_absolute()
                    or ".." in path.parts
                    or not re.fullmatch(r"[A-Za-z0-9_./+-]+", f.filename)
                ):
                    raise ValueError("制造包内文件须使用安全英文名称")
                if f.is_dir():
                    continue
                content = z.read(f)
                gerber |= b"%FS" in content and b"%MO" in content and b"M02*" in content
                drill |= (
                    b"M48" in content
                    and (b"METRIC" in content or b"INCH" in content)
                    and b"M30" in content
                )
            if not (gerber and drill):
                raise ValueError("制造包缺少 RS-274X 或 Excellon")
    return data
