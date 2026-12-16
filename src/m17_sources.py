"""只读核验 M17 诊断资料。不连接电源、示波器或调试探针。"""

import csv
import itertools
import math
import re

from m02 import ROOT
from m10 import file_digest


def require(value, reason):
    if not value:
        raise ValueError(reason)


def text(x):
    return isinstance(x, str) and bool(x.strip())


def number(x):
    require(type(x) in (int, float) and math.isfinite(x), "读数不是有限数")
    return x


def file_for(item, base):
    path = (base / item["file"]).resolve()
    require(
        path.is_relative_to(base.resolve())
        and path.is_relative_to(ROOT)
        and not any(part.lower().endswith((".eprj3", ".epcb2", ".esch2")) for part in path.parts)
        and path.is_file()
        and path.stat().st_size
        and file_digest(path) == item["sha256"],
        "证据越界、为空或摘要失效",
    )
    return path


def safety(state, case, kind):
    s = state.get("module_results", {}).get("S7", {})
    require(
        (s.get("complete") is True or (kind == "project" and s.get("offline_only") is True))
        and s.get("data_kind") == kind
        and all(text(case.get(k)) and case[k] == s.get(k) for k in ("sample", "version", "domain"))
        and text(s.get("record")),
        "等待同版样机 S7 安全放行",
    )
    require(case["domain"] in ("低压", "市电", "高压"), "电压类别不明")
    if kind == "project":
        from s7 import verify_sample

        verify_sample(state, case["sample"], case["version"], offline=True)
        require(s.get("evidence"), "等待 S7 安全记录")
        file_for(s["evidence"], ROOT / "projects")
    if case["domain"] != "低压":
        require(
            s.get("special_passed") is True and text(s.get("special_record")),
            "等待市电或高压专项安全程序",
        )
    return s


def verify_source(review, source, uuid, finish_digest, base):
    sha = source.get("source_sha256")
    require(text(sha) and re.fullmatch("[a-f0-9]{64}", sha), "缺少有效的文档源指纹")
    if review is not None:
        sealed = (review.get("handoff") or {}).get("M11", {}).get("sources", {})
        require(
            review["data_kind"] == "project"
            and review["review_ready"] is True
            and review["pcb_uuid"] == uuid
            and review["finish_digest"] == finish_digest
            and sha == sealed.get(uuid),
            "缺少同板、同版的 M09 原生文档源指纹",
        )
        return
    from m02 import read_json
    from s13_source import verify_capture

    require(source.get("capture"), "无 M09 封存记录，需提供 CLI 采集快照")
    identity = verify_capture(read_json(file_for(source["capture"], base)))
    require(
        identity["pcb"] == uuid
        and identity["source_sha256"] == sha
        and text(source.get("project_uuid"))
        and identity["project"] == source["project_uuid"]
        and identity["version"] == source["version"],
        "采集快照与工程版本不符",
    )


def project(state, case, base, kind):
    source = case["engineering"]
    sch = state["schematic"]
    routing = state["routing"]
    finish = state["finishing"]
    layout = routing["handoff"]["M08"]
    require(
        all(x["data_kind"] == kind and x["review_ready"] is True for x in (sch, routing, finish)),
        "原理图或 PCB 交接未就绪",
    )
    require(
        sch["fingerprint"] == source["schematic"]
        and source["routing"]
        == routing["routing_digest"]
        == layout["routing_digest"]
        == finish["routing_digest"]
        and layout["pcb_uuid"] == source["pcb_uuid"]
        and state["rigor_level"] == layout["rigor_level"] == sch["handoff"]["rigor_level"],
        "工程指纹或级别不符",
    )
    if kind == "project":
        if state.get("drc_review") is None:
            require(source.get("version") == case["version"], "样机与快照版本不符")
        verify_source(
            state.get("drc_review"), source, layout["pcb_uuid"], finish["finish_digest"], base
        )
        pcb = state["pcb_preflight"]
        require(
            pcb["fingerprint"] == sch["fingerprint"]
            and pcb["handoff"]["M06"]["pcb_uuid"] == layout["pcb_uuid"]
            and state["layout"]["layout_digest"] == routing["layout_digest"],
            "PCB 并非该版原理图导入",
        )
        require(
            text(source.get("binding_ref")) and text(layout.get("readback_sha256")),
            "缺少工程与原生读回对应依据",
        )
    net = case["net"]
    pins = sch["handoff"]["pin_nets"]
    route = layout["routes"][net]
    pads = {p["ref"] + "." + p["pin"]: p["xy"] for p in route["pads"]}
    expected = {
        ref + "." + pin for ref, values in pins.items() for pin, name in values.items() if name == net
    }
    site = case["site"]
    require(
        site in pads and expected == set(pads) and route["tracks"],
        "测点或网络与 PCB 不符",
    )
    length = sum(math.dist(t["a"], t["b"]) for t in route["tracks"])
    require(
        number(length) > 0 and abs(length - routing["length_mm"][net]) < 0.001,
        "走线长度与 M07 不符",
    )
    limits = source["limits"]
    require(
        text(limits["basis"])
        and number(limits["max_mm"]) > 0
        and type(limits["max_vias"]) is int
        and limits["max_vias"] >= 0,
        "缺少项目约束依据",
    )
    risks = []
    if length > limits["max_mm"]:
        risks.append(f"走线 {length:.3f} mm 超过 {limits['max_mm']} mm")
    if len(route["vias"]) > limits["max_vias"]:
        risks.append(f"过孔 {len(route['vias'])} 个超过 {limits['max_vias']} 个")
    if route.get("split") is True:
        risks.append("跨参考面分割")
    return {
        "pads": pads,
        "length_mm": round(length, 4),
        "layers": sorted({t["layer"] for t in route["tracks"]}),
        "vias": [v["xy"] for v in route["vias"]],
        "plane": route.get("plane_ref") or "参考面待核",
        "split": route.get("split"),
        "risks": risks,
        "basis": limits["basis"],
        "source": source,
    }


def measurement(item, base):
    metric = item["metric"]
    require(
        all(text(item[k]) for k in ("condition", "instrument", "basis", "unit", "site")),
        "测点、工况或仪器不明",
    )
    require(metric in ("frequency", "vpp", "min", "max", "mean", "reading"), "读数类型未知")
    if metric == "reading":
        require(text(item["record"]), "缺读数出处")
        actual = number(item["value"])
    else:
        path = file_for(item, base)
        require(
            path.suffix.lower() == ".csv" and path.stat().st_size <= 32 * 1024 * 1024,
            "波形须为不超过 32 MiB 的 CSV",
        )
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = csv.DictReader(stream)
            pairs = [(number(float(row["time_s"])), number(float(row["value"]))) for row in rows]
        require(
            len(pairs) >= 3 and all(b[0] > a[0] for a, b in itertools.pairwise(pairs)),
            "波形采样时序无效",
        )
        vals = [v for _, v in pairs]
        if metric == "frequency":
            threshold = number(item["threshold"])
            rising = [b[0] for a, b in itertools.pairwise(pairs) if a[1] < threshold <= b[1]]
            require(item["unit"] == "Hz" and len(rising) >= 3, "频率单位或有效上升沿不足")
            actual = (len(rising) - 1) / (rising[-1] - rising[0])
        else:
            actual = {
                "min": min(vals),
                "max": max(vals),
                "vpp": max(vals) - min(vals),
                "mean": sum(vals) / len(vals),
            }[metric]
    low, high = map(number, item["expected"])
    require(low <= high, "期望范围倒置")
    return {**item, "actual": round(number(actual), 9), "inside": low <= actual <= high}


def photo(item, base, kind):
    require(
        item["clear"] is True
        and text(item["reviewer"])
        and all(
            item[k] in ("正常", "异常", "未知") for k in ("solder", "orientation", "burn", "presence")
        ),
        "需清晰板照与逐项复核",
    )
    if kind == "project":
        from PIL import Image

        path = file_for(item, base)
        with Image.open(path) as im:
            require(im.format in ("JPEG", "PNG"), "仅接收 JPEG/PNG")
            width, height = im.size
            im.verify()
        with Image.open(path) as im:
            im.load()
        x, y, w, h = item["roi"]
        require(
            all(type(n) is int for n in (x, y, w, h))
            and min(x, y) >= 0
            and min(w, h) > 0
            and x + w <= width
            and y + h <= height,
            "实物板照标注越界",
        )
        return {**item, "size": [width, height]}
    require(item.get("simulated") is True, "合成案例需要明确标注")
    return item
