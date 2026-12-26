"""S11 读取带表格的手册，生成可供格式转换的符号、封装和逐脚抽检表。"""
import argparse
from collections import Counter
import json
from math import hypot, isfinite
from pathlib import Path
import re

from m02 import ROOT, read_json
from m10 import digest, file_digest

FIELDS = {"Pin", "Name", "Type", "Group", "Default", "Remap", "Side", "Index"}
TYPES = {"power_in", "power_out", "input", "output", "bidirectional", "tri_state",
         "passive", "free", "unspecified", "open_collector", "open_emitter", "no_connect"}
GROUPS = {"POWER": "电源", "IO": "IO", "ANALOG": "模拟"}
RULES = {"decouple_mm", "diff_ohm", "thermal_vias"}


def need(ok, message):
    if not ok:
        raise ValueError("S11 " + message)


def local(path, kind):
    root = ROOT / {"project": "projects", "fixture": "tests"}[kind]
    path = (ROOT / path).resolve()
    need(not any(part.lower().endswith((".eprj3", ".epcb2", ".esch2")) for part in path.parts), "请通过 CLI 读取原生工程")
    need(path.is_relative_to(root) and path.is_file(), "输入须为对应目录内的文件")
    return path


def positive(x):
    need(type(x) in (int, float) and isfinite(x) and x > 0, "尺寸或工艺参数无效")
    return x


def extract(spec):
    import pdfplumber
    pdf = local(spec["pdf"], spec["data_kind"])
    sha = file_digest(pdf)
    need(pdf.suffix.lower() == ".pdf" and sha == spec["sha256"], "PDF 版本已变化")
    pins, dims, origins = {}, {}, {}
    aliases = spec.get("columns", {})
    af = spec["af_columns"]
    need(len(set(af)) == len(af) and not set(af) & FIELDS, "AF 列映射冲突")
    with pdfplumber.open(pdf) as book:
        for item in spec["tables"]:
            page = item["page"]
            need(1 <= page <= len(book.pages), "物理页码越界")
            section = book.pages[page-1]
            if "bbox" in item:
                section = section.crop(tuple(item["bbox"]))
            tables = section.extract_tables(item.get("settings", {}))
            idx = item.get("index", 0)
            need(0 <= idx < len(tables) and len(tables[idx]) > 1, f"第 {page} 页表格不清")
            header, *rows = tables[idx]
            keys = [aliases.get((k or "").strip(), (k or "").strip()) for k in header]
            supplied = set(spec.get("pin_fields", []))
            need(supplied <= {"Type","Group","Side","Index"} and not supplied.intersection(keys),
                 "图示补充字段不可覆盖已抽取列")
            need(len(keys) == len(set(keys)) and (set(keys) | supplied == FIELDS | set(af)
                 or set(keys) == {"Key", "Value"}), f"第 {page} 页表头有未映射列或漏列")
            for line, raw in enumerate(rows, 2):
                position = f"p.{page} 表{idx+1} 行{line}"
                need(len(raw) == len(keys) and all(v and v.strip() and not re.search(
                    r"[\x00-\x1f?？�]", v.strip()) for v in raw), position+" 单元格模糊、换行或留空")
                r = dict(zip(keys, (v.strip() for v in raw)))
                if "Key" in r:
                    key = spec.get("dimension_names", {}).get(r["Key"], r["Key"])
                    need(key not in dims, position+" 尺寸或规则重名")
                    dims[key] = float(r["Value"])
                    need(isfinite(dims[key]), position+" 数值无效")
                    origins[key] = position
                    continue
                n = r["Pin"]
                if supplied:
                    annotation = spec["diagram_pins"][n]
                    need(set(annotation)==supplied, n+" 图示补充字段缺失")
                    r.update({k:str(v) for k,v in annotation.items()})
                need(n not in pins and r["Name"] != "-" and r["Type"] in TYPES
                     and r["Group"] in GROUPS and r["Side"] in ("L", "R", "B", "T", "EP", "XY"),
                     position+" 脚号重复、名称、类型或方位异常")
                need(r["Index"].isdigit() and r["Default"] != "-" and r["Remap"] != "-",
                     position+" 序号、默认态或重映射不明")
                pins[n] = dict(name=r["Name"], type=r["Type"], group=r["Group"],
                               default=r["Default"], remap=r["Remap"], side=r["Side"],
                               index=int(r["Index"]), af={k: r[k] for k in af}, source=position)
    need(len(pins) == positive(spec["count"]) and dims, "手册未覆盖全部脚号或机械尺寸")
    need(sha == file_digest(pdf), "抽取期间 PDF 改变")
    return dict(pins=pins, dimensions=dims, locations=origins, sha256=sha)


def ipc(d, policy):
    """IPC-7351 外伸引脚 Zmax、Gmin、Xmax，目标值与容差由项目指定。"""
    f, p = positive(policy["fabrication"]), positive(policy["placement"])
    def allowance(key):
        lo, hi = positive(d[key+"min"]), positive(d[key+"max"])
        need(lo <= hi, key+" 公差方向不符")
        return hypot(hi-lo, f, p)
    toe, heel, side = (policy[k] for k in ("toe", "heel", "side"))
    need(all(type(v) in (float,int) and isfinite(v) for v in (toe, heel, side)), "外扩参数无效")
    z = d["Lmin"] + 2*toe + allowance("L")
    g = d["Smax"] - 2*heel - allowance("S")
    x = d["Wmin"] + 2*side + allowance("W")
    need(z > g > 0 and 0 < x < positive(d["pitch"]), "IPC 焊盘重叠或尺寸倒置")
    return {"Zmax": z, "Gmin": g, "Xmax": x}


def grid(width, height, nx, ny):
    need(all(type(n) is int and 1 <= n <= 100 for n in (nx, ny)), "阵列数量无效")
    for row in range(ny):
        for col in range(nx):
            yield [(col+.5-nx/2)*width/nx, (row+.5-ny/2)*height/ny]


def footprint(data, spec):
    from shapely.geometry import Polygon, box
    d, pins = data["dimensions"], data["pins"]
    count = Counter(r["side"] for r in pins.values())
    pads, windows, vias, shapes = {}, [], [], {}
    need(count["EP"] <= 1, "多个 EP 须按独立热焊盘方案复核")
    land = ipc(d, spec["ipc"]) if set(count) & set("LTRB") else {}
    for n, pin in pins.items():
        s, i = pin["side"], pin["index"]
        if s == "XY":
            # 直接使用受控推荐焊盘顶点，禁止把异形轮廓强套外伸引脚公式。
            vertices = [[d[x], d[y]] for x, y in spec["polygons"][n]]
            shape = Polygon(vertices)
            need(shape.is_valid and shape.area > 0, n+" 异形焊盘自交或退化")
            center = shape.representative_point()
            x, y = center.x, center.y
            anchor = min(.05, center.distance(shape.boundary))
            need(anchor > .001, "异形锚点无空间")
            pads[n] = dict(x=x, y=y, w=anchor, h=anchor, polygon=vertices)
        else:
            if s == "EP":
                x = y = 0
                w, h = positive(d["EPx"]), positive(d["EPy"])
                t = spec["thermal"]
                need(t["filled_capped"] is True, "热焊盘盘中孔须确认填孔电镀及平整化")
                nx, ny = t["windows"]
                gap = positive(t["web"])
                for cx, cy in grid(w, h, nx, ny):
                    windows.append(dict(x=cx, y=cy, w=positive(w/nx-gap), h=positive(h/ny-gap)))
                coverage = sum(r["w"]*r["h"] for r in windows)/(w*h)
                need(0 < t["min_cover"] <= coverage <= t["max_cover"] < 1, "钢网面积比越界")
                drill, ring = positive(t["drill"]), positive(t["ring"])
                nx, ny = t["vias"]
                for cx, cy in grid(w, h, nx, ny):
                    need(drill+2*ring < min(w/nx, h/ny), "过孔阵列未留足环宽")
                    vias.append(dict(x=cx, y=cy, drill=drill, diameter=drill+2*ring, pad=n))
                need(len(vias) == d["thermal_vias"], "热过孔数与手册不符")
            else:
                need(i < count[s], n+" 侧边序号越界")
                radius = (land["Zmax"]+land["Gmin"])/4
                offset = (i-(count[s]-1)/2)*d["pitch"]
                x, y = {"L":(-radius,offset), "B":(offset,radius),
                        "R":(radius,-offset), "T":(-offset,-radius)}[s]
                w, h = (land["Zmax"]-land["Gmin"])/2, land["Xmax"]
                if s in ("B", "T"):
                    w, h = h, w
            shape = box(x-w/2,y-h/2,x+w/2,y+h/2)
            pads[n] = dict(x=x,y=y,w=w,h=h,thermal=s=="EP")
        for other, old in shapes.items():
            need(shape.distance(old) >= positive(spec["clearance"]), f"{n} 与 {other} 焊盘间距不足")
        shapes[n] = shape
    return dict(pads=pads, windows=windows, vias=vias, land=land)


def build(spec):
    data = extract(spec)
    name = spec["mpn"]
    need(re.fullmatch(r"[a-zA-Z0-9_+-]+", name), "文件名需为安全英文型号")
    need(spec["revision"].strip() and spec["package"].strip(), "手册或封装版本为空")
    fp = footprint(data, spec)
    from copy import deepcopy
    groups = {g: {n: deepcopy(p) for n,p in data["pins"].items() if p["group"] == g} for g in GROUPS}
    limits = {k: positive(v) for k,v in data["dimensions"].items() if k in RULES}
    need(bool(limits) and set(spec["not_applicable"]) == RULES-set(limits)
         and all(s.strip() for s in spec["not_applicable"].values()), "硬约束缺失，需说明不适用项")
    need(bool(fp["vias"]) == ("thermal_vias" in limits), "热焊盘与过孔要求不一致")
    return dict(mpn=name, package=spec["package"], revision=spec["revision"], data=data,
                symbol=groups, footprint=fp, rules=limits, spec=digest(spec))


def crosscheck(model):
    pins = model["data"]["pins"]
    symbols = [(n,g,p) for g, group in model["symbol"].items() for n,p in group.items()]
    pads = model["footprint"]["pads"]
    need(len(symbols) == len(pads) == len(pins) and set(pins) == set(pads) ==
         {n for n,g,p in symbols}, "手册、符号、焊盘脚数或编号不一致")
    centers=set()
    for n,g,p in symbols:
        point=(pads[n]["x"],pads[n]["y"])
        need(point not in centers,n+" 与另一焊盘中心重合")
        centers.add(point)
        positive(pads[n]["w"])
        positive(pads[n]["h"])
        need(p == pins[n] and g == p["group"], n+" 名称、复用、分组或电气类型不一致")
    return digest(model)


def validate(spec, review):
    model = build(spec)
    key = crosscheck(model)
    need(review["approval"] == key and review["diagram"].strip() and not review["unclear"],
         "手册图示待确认")
    need(review["pins"] == list(model["data"]["pins"]) and
         sorted(review["dimensions"]) == sorted(model["data"]["dimensions"]),
         "逐脚或尺寸图示未复核完")
    return model


def required(part):
    count = len(part.get("pins", {}).get("datasheet", {}))
    role = str(part.get("category",""))+" "+str(part.get("role",""))
    return (part.get("s11") is True or part.get("irregular_pad") is True or
            part.get("needs_library") is True and (count >= 100 or any(
                word in role.upper() for word in ("MCU", "FPGA", "PMIC", "主控"))))


def reconcile(part, record, kind):
    info = record["s11"]
    spec, review = (read_json(local(info[k], kind)) for k in ("spec","review"))
    from m03 import SOURCES
    doc = next((record["sources"][k] for k in SOURCES if k in record["sources"]), {})
    need(spec["data_kind"] == kind and spec["mpn"] == part["mpn"] and
         spec["package"] == part["package"] and spec["revision"] == doc.get("revision"),
         "型号、手册版本或封装不一致")
    model = validate(spec, review)
    from s11_export import audit, symbol, footprint as render
    folder = local(info["spec"],kind).parent/"generated"/digest(model)
    sym, mod = ((folder/(spec["mpn"]+suffix)).read_text(encoding="utf8")
                for suffix in (".kicad_sym",".kicad_mod"))
    need(sym == symbol(model) and mod == render(model) and read_json(folder/"Library.json") == model
         and audit(model,sym,mod) == (folder/"抽检表.md").read_text(encoding="utf8"),
         "库文件已变化，需重新生成并核对")
    pins = model["data"]["pins"]
    expected = {n:p["name"] for n,p in pins.items()}
    types = {n:p["type"] for n,p in pins.items()}
    actual = part["pins"]
    need(actual["symbol"] == actual["datasheet"] == expected and
         record["symbol_types"] == record["datasheet_types"] == types and
         Counter(actual["pads"]) == Counter(expected.keys()), "编辑器回查与手册不符，禁止入库")
    return {"library_digest": digest(model), "rules": model["rules"], "pins": pins,
            "thermal_array": model["footprint"]["vias"],
            "manual_sha256": model["data"]["sha256"], "diagram": review["diagram"]}


def board_limits(source, impedance):
    constraints = {}
    for ref, code in source["part_codes"].items():
        if code not in source["S11"]:
            continue
        lib = source["S11"][code]
        limits = lib["rules"]
        if "diff_ohm" in limits:
            pairs = {n for n in source["pin_nets"][ref].values() if n and source["networks"][n].get("pair")}
            need(pairs and all(impedance[n]["target_ohm"] == limits["diff_ohm"] for n in pairs),
                 ref+" 差分网络与手册阻抗不符，多个阻抗域须另行分组核实")
        constraints[ref] = dict(limits, array=lib["thermal_array"])
    need(set(source["S11"]) <= set(source["part_codes"].values()), "未定位全部建库器件")
    return constraints


def check_arrays(source, routes):
    from math import dist
    for ref, rule in source["S11"].items():
        for via in rule["array"]:
            pin = via["pad"]
            center = source["parts"][ref]["pads"][pin]
            net = source["pin_nets"][ref][pin]
            need(net and source["networks"][net]["kind"] in ("power","ground"),
                 ref+" 热焊盘电气连接待核实")
            angle = source["native_positions"][ref][3]
            need(angle % 90 == 0, ref+" 热阵列非正交，须复核坐标变换")
            x,y = via["x"],via["y"]
            if angle % 180:
                x,y = -y,x
            target = [center[0]+x, center[1]+y]
            matches = [v for v in routes[net]["vias"] if dist(v["xy"],target) < 1e-5
                       and abs(v["drill_mm"]-via["drill"]) < 1e-5
                       and abs(v["pad_mm"]-via["diameter"]) < 1e-5 and v.get("filled_capped") is True]
            need(len(matches)==1, f"{ref}.{pin} 热孔 {target} 的位置、孔径、环宽或填孔记录不符")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec", type=Path)
    p.add_argument("--review", type=Path)
    args = p.parse_args()
    spec = read_json(args.spec)
    local(args.spec, spec["data_kind"])
    if not args.review:
        model = build(spec)
        print(json.dumps({"approval": crosscheck(model), "review": model["data"],
                          "land": model["footprint"]["land"]}, ensure_ascii=False, indent=2))
        return
    from s11_export import export
    from m13_runtime import write_session
    with write_session():
        model = validate(spec, read_json(local(args.review, spec["data_kind"])))
        folder = args.spec.resolve().parent/"generated"/crosscheck(model)
        export(model, folder)
        print(folder.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError, IndexError) as exc:
        raise SystemExit(f"S11 暂停　{exc}。请确认原页、图示和逐脚数据，模糊处请提供更清晰的手册页。") from exc
