"""从指定的历史工程 PCB 只读采集，保留所有外部连接，按网络边界切分。"""

import hashlib
import json
import re

from m01 import query
from m02 import ROOT, read_json, text_value
from m05_eda import check_session
from m10 import digest, file_digest
from m11_source import active_source
from s12 import number


def need(ok, reason):
    if not ok:
        raise ValueError("S13 " + reason)


def local(name, kind):
    area = ROOT / {"fixture": "tests", "project": "projects"}[kind]
    path = (ROOT / name).resolve()
    need(
        not any(part.lower().endswith((".eprj3", ".epcb2", ".esch2")) for part in path.parts),
        "请通过 CLI 读取原生工程",
    )
    need(path.is_relative_to(area) and path.is_file(), "文件不存在或越出许可目录")
    return path


def evidence(item, kind):
    path = local(item["file"], kind)
    need(path.stat().st_size and file_digest(path) == item["sha256"], "文件为空或摘要变化")
    return path


READ = """
const a=__CLI__.args;
async function guard() {
 if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid!==a.project ||
     (await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid!==a.pcb) throw Error("工程或PCB不匹配");
}
await guard();
const rows=[];
for(const c of await eda.pcb_PrimitiveComponent.getAll()){
 const pads=await c.getAllPins();
 rows.push({ref:c.getState_Designator(),code:c.getState_SupplierId()||null,
            footprint:c.getState_Footprint()?.uuid||null,
            pads:pads.map(p=>[p.getState_PadNumber(),p.getState_Net()||null])});
}
await guard();
return rows;
"""


def capture(source, session, client="lceda-pro"):
    def fingerprint():
        return hashlib.sha256(
            active_source(client, session, source["project"], source["pcb"])
        ).hexdigest()

    need(
        all(text_value(source[k]) for k in ("project", "pcb", "version", "origin", "reuse_basis")),
        "工程标识、版本、出处及复用依据须齐全",
    )
    check_session(client, session, source["pcb"])
    methods = {
        "DMT_Project": ["getCurrentProjectInfo"],
        "DMT_Pcb": ["getCurrentPcbInfo"],
        "PCB_PrimitiveComponent": ["getAll"],
        "IPCB_PrimitiveComponent": [
            "getState_Designator",
            "getState_SupplierId",
            "getState_Footprint",
            "getAllPins",
        ],
        "IPCB_PrimitivePad": ["getState_PadNumber", "getState_Net"],
    }
    for cls, names in methods.items():
        for name in names:
            doc = query(client, "doc", "api", "--class-name", cls, "--method-name", name)
            need(
                doc.get("returns") and not any(p["required"] for p in doc["params"]),
                "请重新核实 " + cls + "." + name,
            )

    def collect():
        return query(
            client,
            "invoke",
            "--session",
            session,
            "--timeout",
            "25000",
            "--code",
            READ,
            "--args",
            json.dumps({k: source[k] for k in ("project", "pcb")}),
        )

    original = fingerprint()
    rows = collect()
    need(rows and rows == collect() and fingerprint() == original, "采集期间源工程发生变化")
    identity = {k: source[k] for k in ("project", "pcb", "origin", "version", "reuse_basis")}
    identity["source_sha256"] = original
    return {
        "data_kind": "project",
        "source": identity,
        "rows": rows,
        "capture_digest": digest([identity, rows]),
    }


def validate_bench(record, kind, binding, version, scope):
    row = read_json(evidence(record, kind))
    need(
        row["data_kind"] == kind
        and row["type"] == "bench"
        and row["binding"] == binding
        and row["version"] == version
        and row["scope"] == scope
        and row["passed"] is True
        and all(text_value(row[k]) for k in ("sample", "conditions", "reviewer"))
        and row["measurements"],
        "缺少同一子系统、版本和工况的实测签核",
    )
    for m in row["measurements"]:
        need(
            text_value(m["point"])
            and text_value(m["unit"])
            and number(m["min"]) <= number(m["value"]) <= number(m["max"]),
            "实测值越限",
        )
    return row


def verify_capture(snap):
    source = snap["source"]
    need(
        snap["data_kind"] == "project"
        and snap["rows"]
        and re.fullmatch("[0-9a-f]{64}", source.get("source_sha256") or "")
        and snap.get("capture_digest") == digest([source, snap["rows"]]),
        "缺少同版 CLI 来源指纹，请重新采集历史工程",
    )
    return source


def extract(req):
    kind = req["data_kind"]
    if "asset_ref" in req:
        need("asset" not in req, "请指定唯一资产来源")
        saved = read_json(evidence(req["asset_ref"], kind))
        need(saved["data_kind"] == kind, "不能跨案例和工程加载资产")
        spec = saved["spec"]
    else:
        spec = req["asset"]
    snap = read_json(evidence(spec["snapshot"], kind))
    source = snap["source"]
    need(
        snap["data_kind"] == kind
        and all(
            text_value(source[k]) for k in ("project", "pcb", "version", "origin", "reuse_basis")
        ),
        "采集类型、来源或复用依据缺失",
    )
    if kind == "project":
        verify_capture(snap)
    rows, nets = {}, {}
    for item in snap["rows"]:
        ref = item["ref"]
        need(text_value(ref) and ref not in rows, "位号重复或缺失")
        pins = {}
        for pin, net in item["pads"]:
            need(
                text_value(pin) and pin not in pins and (net is None or text_value(net)),
                ref + " 焊盘号或网络有歧义",
            )
            pins[pin] = net
            if net:
                nets.setdefault(net, set()).add(ref)
        rows[ref] = {"pins": pins, "code": item["code"], "footprint": item["footprint"]}
    ports = spec["ports"]
    found, queue = {}, list(spec["seeds"])
    while queue:
        ref = queue.pop()
        if ref in found:
            continue
        need(ref in rows and ref in spec["members"], "内部网络连到了未批准器件 " + ref)
        row = rows[ref]
        part = req["catalog"][spec["members"][ref]]
        need(
            row["pins"]
            and (
                row["code"] == part["code"]
                or (not row["code"] and text_value(spec.get("manual_codes", {}).get(ref)))
            )
            and row["footprint"] == part["footprint"]
            and text_value(row["footprint"])
            and set(row["pins"]) == set(part["pads"])
            and text_value(part["datasheet"]),
            ref + " 料号、封装、手册或引脚不符",
        )
        found[ref] = dict(row, code=part["code"])
        for pin, net in row["pins"].items():
            if net is None:
                need(text_value(spec.get("nc", {}).get(ref + "." + pin)), "未连接脚缺依据")
            elif net not in ports:
                need(len(nets[net]) > 1, net + " 内部网络只有单一器件")
                queue.extend(nets[net] - found.keys())
    used = {n for r in found.values() for n in r["pins"].values() if n}
    need(
        found and set(found) == set(spec["members"]) and ports and set(ports) <= used,
        "边界端口或资产成员不齐",
    )
    entry = {
        "data_kind": kind,
        "source": source,
        "name": spec["name"],
        "snapshot": spec["snapshot"]["sha256"],
        "topology": found,
        "ports": ports,
        "nc": spec.get("nc", {}),
        "rules": spec["rules"],
        "manual_codes": spec.get("manual_codes", {}),
        "parts": {r: req["catalog"][v["code"]] for r, v in found.items()},
    }
    binding = digest(entry)
    grade = "参考级"
    proof = spec.get("bench")
    if proof:
        validate_bench(proof, kind, binding, source["version"], spec["name"])
        if kind == "project":
            grade = "已验证"
    result = dict(entry, binding=binding, grade=grade, bench=proof, spec=spec)
    if "asset_ref" in req:
        need(saved == result, "资产内容已变化，请重新提取并核对证据")
    return result
