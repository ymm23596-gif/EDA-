"""Read-only review of single-board Pro .epro2 exports. Never calls an EDA writer."""
import argparse
import json
import math
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from routing_style import inspect_routes


def documents(path):
    if Path(path).suffix.lower() != ".epro2":
        raise ValueError("只接受 .epro2 导出包")
    docs = defaultdict(list)
    with zipfile.ZipFile(path) as z:
        items = [v for v in z.infolist() if v.filename.lower().endswith(".epru")]
        if len(items) != 1 or items[0].file_size > 32 * 1024**2:
            raise ValueError("要求单一设计流，解压后不超过 32 MiB")
        doc = None
        for no, raw in enumerate(z.read(items[0]).decode("utf-8-sig").splitlines()):
            if not raw.strip():
                continue
            header, sep, data = raw.partition("||")
            if not sep:
                raise ValueError("设计记录格式不支持")
            head = json.loads(header)
            kind = head["type"]
            body = json.loads(data.removesuffix("|")) if data != "|" else None
            if kind == "DOCHEAD":
                doc = {}
                docs[body["docType"]].append(doc)
            if doc is None:
                raise ValueError("缺少文档头")
            key = (kind, head.get("id", no))
            if body is None:
                doc.pop(key, None)
            else:
                doc[key] = body
    if len(docs["PCB"]) != 1:
        raise ValueError("请提供仅含一块 PCB 的工程，避免跨板混算")
    return docs


def rows(doc, kind):
    return [(i, b) for (k, i), b in doc.items() if k == kind]


def attrs(doc):
    out = defaultdict(dict)
    for _, b in rows(doc, "ATTR"):
        out[b["parentId"]][b["key"]] = b.get("value")
    return out


def schematic(pages):
    parts, coverage = {}, []
    for page in pages:
        a = attrs(page)
        points = []
        for i, b in rows(page, "COMPONENT"):
            r = a[i].get("Designator")
            if not r:
                continue
            model = (a[i].get("Manufacturer Part") or "", a[i].get("Name") or "")
            if parts.setdefault(r, model) != model:
                raise ValueError("图页存在冲突位号 " + r)
            points.append((b["x"], b["y"]))
        frames = [b for _, b in rows(page, "RECT") if b.get("strokeStyle") == "SHORT_DASH"]
        def inside(x, y, b):
            return ((x-b["dotX1"])*(x-b["dotX2"]) <= 0
                    and (y-b["dotY1"])*(y-b["dotY2"]) <= 0)
        coverage.append(dict(anchors=len(points), frames=len(frames),
                             inside=sum(any(inside(x, y, b) for b in frames) for x, y in points)))
    return parts, coverage


def power(parts, pins):
    """Targeted hypotheses for known pinouts. Missing evidence never implies a pass."""
    findings = []
    pairs = defaultdict(set)
    for r, p in pins.items():
        if len(p) == 2 and all(p.values()):
            pairs[frozenset(p.values())].add(r)
    for ref, (model, _) in parts.items():
        p = pins.get(ref, {})
        if model == "MT3608":
            sw, vin = p.get("1"), p.get("4")
            if not sw or not vin or sw == vin:
                findings.append(f"{ref} 开关脚和输入脚网络缺失或短接")
                continue
            if not any(r.startswith("L") for r in pairs[frozenset((sw, vin))]):
                findings.append(f"{ref} 未识别到 {vin} 与 {sw} 间的直连电感，核对输入路径")
            for nets, refs in pairs.items():
                if sw in nets and any(r.startswith("L") for r in refs) and any(r.startswith("D") for r in refs):
                    findings.append(f"{ref} {'/'.join(sorted(refs))} 电感与二极管并联于 {'/'.join(sorted(nets))}，核对升压拓扑和极性")
        if model == "DW01A" and p.get("2") and p.get("6"):
            bridges = [r for r in pairs[frozenset((p["2"], p["6"]))]
                       if r.startswith("R") and parts.get(r, ("", ""))[1].split(" ")[0] in {"0R", "0Ω", "0"}]
            if bridges or p["2"] == p["6"]:
                findings.append(f"{ref} CSI 与 VSS 同网或被 {'/'.join(sorted(bridges))} 短接，复核保护检测")
        if model == "FS8205A" and p.get("1") and p["1"] == p.get("3") and p.get("2") and p["2"] == p.get("5"):
            findings.append(f"{ref} 1/3 同网且 2/5 同网，核对双 MOS 管脚定义及反向串联路径")
        if model == "STM32H743VIT6" and p.get("48") and p["48"] == p.get("73"):
            for u, (name, _) in parts.items():
                if name.startswith("ME6211") and pins.get(u, {}).get("5") == p["48"]:
                    findings.append(f"{ref} VCAP 接 {u} 输出，需确认稳压器旁路配置及上电时序")
    return findings


def connectors(board, refs, footprints, outline):
    # Only top-side footprints with a known local -Y mating direction.
    known = {"USB-C-SMD_CQ-USB-TYPE-C", "RJ45-TH_HR911105A",
             "USB-SMD_HDMI-A", "USB-A-TH_SIDE-SINK-USB-A"}
    results = {}
    for i, b in rows(board, "COMPONENT"):
        r = refs[i].get("Designator", "")
        name = footprints.get(refs[i].get("Footprint"))
        if not r.startswith("J") and name not in known:
            continue
        results[r] = "人工核对"
        if name not in known or b["layerId"] != 1 or not outline:
            continue
        _, left, top, w, h, *_ = outline
        x, y = b["x"]-left, top-b["y"]
        dist = [h-y, w-x, y, x]
        edge = dist.index(min(dist))
        if dist.count(min(dist)) == 1 and b["angle"] % 90 == 0:
            face = int(b["angle"] / 90) % 4
            results[r] = f"近{'下右上左'[edge]}边，朝{'下右上左'[face]}，" + (
                "核对伸出量" if face == edge else "疑似不朝外")
    return results


def review(path, pads=None):
    docs = documents(path)
    board = docs["PCB"][0]
    parts, coverage = schematic(docs["SCH_PAGE"])
    a = attrs(board)
    refs = [a[i].get("Designator") for i, _ in rows(board, "COMPONENT")]
    if not all(refs) or len(refs) != len(set(refs)):
        raise ValueError("PCB 位号缺失或重复")
    pins = defaultdict(dict)
    for serial, b in rows(board, "PAD_NET"):
        _, component, number, *_ = json.loads(serial)
        ref, net = a[component]["Designator"], b["padNet"]
        if pins[ref].setdefault(str(number), net) != net:
            raise ValueError(f"{ref} 同号焊盘网络冲突")
    fp = {rows(doc, "DOCHEAD")[0][1]["uuid"]: rows(doc, "META")[0][1]["title"]
          for doc in docs["FOOTPRINT"] if rows(doc, "META")}
    shapes = [b["path"] for _, b in rows(board, "POLY") if b["layerId"] == 11]
    rect = shapes[0] if len(shapes) == 1 and shapes[0][0] == "R" else None
    layers = [b["layerId"] for _, b in rows(board, "LAYER")
              if b["use"] and b["layerType"] in {"TOP", "BOTTOM", "SIGNAL", "PLANE"}]
    routes = defaultdict(lambda: dict(lines=[], vias=[], arcs=[]))
    for k in ("LINE", "ARC"):
        for _, b in rows(board, k):
            if b["layerId"] not in layers:
                continue
            line = [b[key] for key in ("layerId", "startX", "startY", "endX", "endY", "width")]
            if k == "ARC":
                line.append(b["angle"])
            routes[b["netName"]][k.lower()+"s"].append(line)
    # Separate rounding and tiny escape segments from larger transverse offsets.
    offsets = Counter()
    for route in routes.values():
        for _, x, y, u, v, _ in route["lines"]:
            dx, dy = abs(u - x), abs(v - y)
            if not math.isfinite(dx + dy):
                raise ValueError("非有限走线坐标")
            if min(dx, dy, abs(dx-dy)) > .00051:
                delta = min(dx, dy, abs(dx-dy)/math.sqrt(2)) * .0254
                offsets["under_0.01_mm" if delta < .01 else "at_least_0.01_mm"] += 1
    vias = Counter()
    near = Counter()
    dense = [(p[2], p[3]) for group in (pads or {}).values() if len(group) >= 64 for p in group]
    for _, b in rows(board, "VIA"):
        routes[b["netName"]]["vias"].append((b["centerX"], b["centerY"]))
        size = "/".join("%.2f" % (b[key]*.0254) for key in ("viaDiameter", "holeDiameter"))
        vias[size] += 1
        if any(math.hypot(x-b["centerX"], y-b["centerY"])*.0254 <= 2 for x,y in dense):
            near[size] += 1
    if sum(len(r["lines"]) * (len(r["vias"]) + (0 if not pads else sum(map(len, pads.values()))))
           for r in routes.values()) > 12_000_000:
        raise ValueError("走线和端点规模超出快速复核范围，请分区复核")
    errors = inspect_routes(routes, pads or {})
    return dict(release=False, components=len(refs), layers=layers,
                pages=coverage, schematic_pcb_ref_delta=sorted(set(refs)^set(parts)),
                named_nets=len({v for p in pins.values() for v in p.values() if v}),
                pad_records=len(rows(board, "PAD_NET")), pins_checked=sum(map(len, pins.values())),
                power_review=power(parts, pins),
                connectors=connectors(board, a, fp, rect),
                rectangle_mm=[round(v*.0254, 3) for v in rect[3:5]] if rect else None,
                pours=[[b["layerId"], b["netName"]] for _, b in rows(board, "POUR")],
                explicit_teardrops=len(rows(board, "TEARDROP")),
                via_sizes_mm=vias, lines=sum(len(r["lines"]) for r in routes.values()),
                pad_centres_included=pads is not None,
                off_axis_raw=offsets, within_2mm_of_64plus_pad_part=near if pads else None,
                route_flags=Counter(e["problem"] for e in errors), samples_mil=errors[:10],
                limits="仅抽查已知封装、有限电源模式和显式图元。分框只查锚点，需看图。不能替代 ERC、DRC、手册、装配及上电验证。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(review(args.project), ensure_ascii=False, indent=2, allow_nan=False))
    except (OSError, zipfile.BadZipFile, KeyError, IndexError, TypeError, ValueError, RuntimeError) as exc:
        parser.error(f"未完成复核，不能判定通过。{exc}")
