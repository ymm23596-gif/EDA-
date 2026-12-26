"""S12 从同一已确认基线派生替代方案、ECO 与逐版回归记录。"""
import argparse
from copy import deepcopy
import json
from math import isfinite, pi
from pathlib import Path
import re

from m02 import ROOT, read_json, text_value
from m10 import digest, eligible
from s12_routes import need, reroute

TRIGGERS = {"缺货","停产","目标成本压缩","车规升级","宽温升级","国产替代"}
PROFILES = {"低成本版","全国产替代版","宽温版","车规版","断供替代版"}
LABEL = "参数等同验证"


def number(x, positive=False):
    need(type(x) in (float,int) and isfinite(x) and (not positive or x>0), "参数不是有效数值")
    return x


def compare(old, part, requirements):
    problems = []
    if not set(old["functions"]) <= set(part["functions"]):
        problems.append("功能不全")
    for name, (low,high) in requirements["limits"].items():
        if name not in part["params"] or not number(low)<=number(part["params"][name])<=number(high):
            problems.append(name+" 超出需求窗口")
    if part["package"] not in requirements["packages"] or not text_value(part["mechanical_ref"]):
        problems.append("封装或机械空间未确认")
    if not text_value(part["datasheet"]) or not text_value(part["library_ref"]):
        problems.append("缺手册或逐脚库依据")
    if part["lifecycle"]!="active" or not text_value(part["supply_ref"]):
        problems.append("缺有效供应依据")
    return problems


def remap(ref, old, new, nets):
    def by_role(part):
        roles = {p["role"]:k for k,p in part["pins"].items()}
        need(bool(roles) and all(text_value(r) and r==r.strip() for r in roles)
             and len({r.casefold() for r in roles})==len(roles),ref+" 功能名为空或有大小写歧义")
        need(len(roles)==len(part["pins"]) and all(text_value(r) for r in roles),
             ref+" 功能名歧义，同类电源脚需逐脚编号")
        return roles
    before,after = by_role(old),by_role(new)
    need(before.keys()==after.keys() and set(nets)==set(old["pins"]), ref+" 功能脚增删须人工确认")
    rows, assignments = [],{}
    for role, i in before.items():
        j = after[role]
        a,b = old["pins"][i],new["pins"][j]
        need(a["type"]==b["type"] and text_value(b["type"]), ref+" 引脚类型改变 "+role)
        for pt in (a["xy"],b["xy"]):
            need(len(pt)==2 and all(isfinite(number(x)) for x in pt),ref+" 焊盘坐标无效")
        assignments[j] = nets[i]
        rows.append(dict(ref=ref,role=role,old=i,new=j,net=nets[i],old_xy=a["xy"],new_xy=b["xy"]))
    return rows, assignments


def calculate(rule, chip, parts, catalog):
    ref = rule["ref"]
    params = chip["params"]
    positive = lambda v:number(v,True)
    kind = rule["kind"]
    target = positive(rule["target"])
    if kind=="divider":
        vref = positive(params["vref_v"])
        bottom = positive(parts[rule["fixed"]]["value"])
        ideal = bottom*(target/vref-1)
        actual = lambda x:vref*(1+x/bottom)
        formula = f"R上=R下×(V目标/Vref−1)，R下={bottom:g} Ω，Vref={vref:g} V"
        unit,metric = "ohm","V"
    elif kind in ("filter_R","filter_C"):
        fixed = positive(parts[rule["fixed"]]["value"])
        unit,metric = ("ohm" if kind=="filter_R" else "nF"),"Hz"
        ideal = 1e9/(2*pi*target*fixed)
        actual = lambda x:1e9/(2*pi*x*fixed)
        formula = f"一阶 RC，fc=1/(2πRC)，固定 {fixed:g} "+("nF" if kind=="filter_R" else "Ω")
    elif kind=="drive":
        voltage,internal = positive(params["drive_v"]),positive(params["driver_ohm"])
        need(target<=positive(params["peak_a"]), "目标驱动电流超过器件上限")
        ideal = voltage/target-internal
        actual = lambda x:voltage/(x+internal)
        formula = f"初始峰值近似，R外=V驱动/I上限−R内，V驱动={voltage:g} V，R内={internal:g} Ω"
        unit,metric = "ohm","A"
    else:
        raise ValueError("S12 暂不支持的外围拓扑")
    positive(ideal)
    need(parts[ref]["unit"]==unit and text_value(rule["basis"]),ref+" 计算单位或依据缺失")
    if kind!="drive":
        need(parts[rule["fixed"]]["unit"]==("nF" if kind=="filter_R" else "ohm"),"固定元件单位不符")
    choices = []
    for code in rule["choices"]:
        cand = catalog[code]
        value = positive(cand["value"])
        if (cand["unit"]!=unit or cand["package"]!=parts[ref]["package"] or cand["lifecycle"]!="active"
            or not text_value(cand["supply_ref"]) or not text_value(cand["datasheet"])
            or not text_value(cand["library_ref"])):
            continue
        predicted = actual(value)
        error = abs(predicted/target-1)*100
        if (kind!="drive" or predicted<=target) and error<=number(rule["max_error_pct"]):
            choices.append((error,code,value,predicted))
    need(choices,ref+" 无满足目标误差及封装的备选")
    err,code,x,y = min(choices)
    return code, dict(ref=ref,kind=kind,basis=rule["basis"],formula=formula,unit=unit,ideal=ideal,
                      old=parts[ref]["value"],selected=x,target=target,actual=y,metric=metric,error_pct=err,
                      rationale="在同封装可供应备选中取目标偏差最小值"+("，不得超过峰值上限" if kind=="drive" else ""))


def derive(request, variant):
    base, catalog = request["base"],request["catalog"]
    profile = variant["profile"]
    need(profile in PROFILES and variant["replace"],"缺变体或替换对象")
    parts = {ref:catalog[code] for ref,code in base["bom"].items()}
    assignments = deepcopy(base["pin_nets"])
    need(set(parts)==set(assignments)==set(base["positions"]), "位号、网络和基准位置不完整")
    mapping, comparisons, calculations, changes = [],{},[],{}
    for ref,code in variant["replace"].items():
        old = parts[ref]
        rule = request["targets"][ref]
        need(code in rule["candidates"] and code!=old["code"],ref+" 未指定新料")
        options = {c:compare(old,catalog[c],rule) for c in rule["candidates"]}
        comparisons[ref] = options
        need(not options[code], ref+" 候选不合格 "+str(options[code]))
        part = catalog[code]
        rows, assignments[ref] = remap(ref,old,part,assignments[ref])
        mapping.extend(rows)
        parts[ref]=part
    equations = variant["recalculate"]
    refs = [r["ref"] for r in equations]
    need(len(set(refs))==len(refs) and not set(refs)&set(variant["replace"]), "外围重算目标冲突")
    need(set(refs)=={r for ref in variant["replace"] for r in request["targets"][ref]["peripherals"]},
         "未覆盖所有外围重算项")
    for rule in equations:
        chip = rule["chip"]
        need(chip in variant["replace"] and rule["ref"] in request["targets"][chip]["peripherals"]
             and rule.get("fixed") not in refs,"重算依赖不明或固定件也被重算")
        code, result = calculate(rule,parts[chip],parts,catalog)
        parts[rule["ref"]] = catalog[code]
        calculations.append(result)
    for ref,p in parts.items():
        bounds = variant["temp_c"]
        need(p["lifecycle"]=="active" and text_value(p["supply_ref"]),ref+" 仍有未解决的供应风险")
        need(number(p["temp_c"][0])<=number(bounds[0])<number(bounds[1])<=number(p["temp_c"][1]),
             ref+" 温区不满足整板要求")
        if profile=="全国产替代版":
            need(p["origin"]=="CN" and text_value(p["origin_ref"]),ref+" 缺国产来源证明")
        if profile=="车规版" or variant.get("qualifications"):
            need(variant.get("qualifications") and set(variant["qualifications"])<=set(p["certifications"])
                 and text_value(p["cert_ref"]),ref+" 缺指定认证依据")
        old = catalog[base["bom"][ref]]
        if p["code"]!=old["code"]:
            changes[ref] = {"before":old,"after":p,
                "risks":["需独立审查与实板回归"]+(["封装变化，复核安装与局部走线"] if old["package"]!=p["package"] else [])
                        +(["认证覆盖变化"] if old["certifications"]!=p["certifications"] else [])}
    routes, edits = reroute(base,mapping)
    cost = None
    if request.get("cost_authorized") is True:
        need(text_value(request.get("quote_basis")),"缺同条件报价依据")
        def total(items):
            return round(sum(number(p["unit_cny"],True) for p in items),6)
        cost = dict(before=total(catalog[c] for c in base["bom"].values()),after=total(parts.values()))
        if profile=="低成本版":
            need(cost["after"]<cost["before"] and cost["after"]<=number(variant["ceiling_cny"],True),"目标未达成")
    else:
        need(profile!="低成本版","该变体须有明确的目标压缩授权")
    metrics = {ref:{"before":catalog[base["bom"][ref]]["params"],"after":parts[ref]["params"]}
               for ref in variant["replace"]}
    result = dict(project=request["project"],parent=base["version"],base_digest=digest(base),
                  variant=variant["id"],version=variant["version"],profile=profile,status=LABEL,
                  data_kind=request["data_kind"],requirements_baseline=request["requirements_baseline"],
                  metrics=metrics,comparisons=comparisons,differences=changes,calculations=calculations,
                  pin_map=mapping,pin_nets=assignments,original_routes=base["routes"],routes=routes,changes=edits,
                  outline=base["outline"],holes=base["holes"],positions=base["positions"],region=base["region"],
                  board=base["board"],cost=cost,parts=parts,
                  qualification=variant.get("qualifications",[]),temp_c=variant["temp_c"])
    if not cost:
        for ref,p in parts.items():
            result["parts"][ref]={k:v for k,v in p.items() if k!="unit_cny"}
        for change in changes.values():
            for side in ("before","after"):
                change[side]={k:v for k,v in change[side].items() if k!="unit_cny"}
    return dict(result,id=digest(result))


def family(request):
    need(request["data_kind"] in ("fixture","project") and text_value(request["project"])
         and type(request.get("cost_authorized",False)) is bool
         and request["requirements_baseline"] and request["trigger"] in TRIGGERS,"缺少工程或触发原因")
    need(all(k==p["code"] and p["package"] and p["mpn"] for k,p in request["catalog"].items()),"料号不一致")
    versions = {request["base"]["version"]}
    nodes = {}
    for v in request["variants"]:
        name = v["id"]
        need(re.fullmatch("[a-z][a-z0-9_-]{0,31}",name) and name not in nodes
             and re.fullmatch(r"v\d+\.\d+",v["version"]) and v["version"] not in versions,
             "变体或发布版本冲突")
        versions.add(v["version"])
        nodes[name]=derive(request,v)
    need(nodes,"未指定派生版本")
    return nodes


def select(plan,context):
    choice = plan.get("s12")
    if not choice:
        return None
    path = (ROOT/choice["file"]).resolve()
    kind = plan["data_kind"]
    need(path.is_relative_to(ROOT/("tests" if kind=="fixture" else "projects")),"变体记录越界")
    request = read_json(path)
    need(not request.get("cost_authorized") or context.get("cost_saving_mode") is True,
         "任务模式与变体授权不符")
    node = family(request)[choice["variant"]]
    need(node["id"]==choice["id"] and node["data_kind"]==kind
         and node["requirements_baseline"]==context["requirements_baseline"],"变体基线变化")
    from collections import Counter
    need(Counter(p["code"] for p in node["parts"].values())==
         Counter({p["code"]:p["quantity"] for p in plan["parts"]}),"M02 与变体 BOM 数量不符")
    selected = {p["code"]:p for p in plan["parts"]}
    for ref,p in node["parts"].items():
        row = selected[p["code"]]
        need(row["mpn"]==p["mpn"] and row["package"]==p["package"],ref+" 型号或封装不符")
        if "pins" in p:
            need(row["pins"]["datasheet"]=={k:v["name"] for k,v in p["pins"].items()},ref+" 引脚名称不符")
    return node


def schematic(node, drawing, items):
    need(drawing["revision"]==node["version"] and drawing["board"]==node["board"]
         and drawing["project"]==node["project"] and set(items)==set(node["parts"]), "原理图身份或位号不符")
    for ref,p in node["parts"].items():
        item = items[ref]
        need((item["code"],item["mpn"],item["package"].strip().upper())==
             (p["code"],p["mpn"],p["package"].strip().upper())
             and {n:q.get("net") for n,q in item["pins"].items()}==node["pin_nets"][ref],
             ref+" 器件或引脚网络与变体不符")
        if "unit" in p:
            key,suffix = {"ohm":("resistance","ohm"),"nF":("capacitance","nF")}[p["unit"]]
            need(item[key]==f"{p['value']:g}{suffix}",ref+" 外围参数未同步")


def materialize(node, base, drawing, routing):
    """改动 M04 与 M07 的声明副本，绝不沿用原版放行证据。"""
    sch,pcb = deepcopy(drawing),deepcopy(routing)
    need(sch["data_kind"]==pcb["data_kind"]==node["data_kind"] and
         sch["project"]==node["project"] and sch["board"]==node["board"] and
         sch["revision"]==node["parent"] and pcb["routes"]==node["original_routes"] and
         digest(base)==node["base_digest"],"改版输入不属于原始基线")
    items = {}
    for page in sch["pages"]:
        page["title"]["revision"]=node["version"]
        for obj in page["components"]:
            ref = obj["ref"]
            need(ref not in items and obj["code"]==base["bom"][ref] and
                 {k:v.get("net") for k,v in obj["pins"].items()}==base["pin_nets"][ref],
                 ref+" 旧图料号、脚号或网络变化")
            items[ref]=obj
    for ref,row in node["differences"].items():
        part = row["after"]
        obj = items[ref]
        obj.update(code=part["code"],mpn=part["mpn"],package=part["package"].strip().upper(),editor_ref=part["library_ref"])
        if "unit" in part:
            prop = {"ohm":"resistance","nF":"capacitance"}[part["unit"]]
            obj[prop]=f"{part['value']:g}{part['unit']}"
            rating = "power" if prop=="resistance" else "voltage"
            obj[rating]=part.get(rating)
        else:
            old = obj["pins"]
            obj["pins"]={p["new"]:old[p["old"]] for p in node["pin_map"] if p["ref"]==ref}
            for k in ("pin_review_ref","unit_pins","fanout_note"):
                obj.pop(k,None)
    sch.update(revision=node["version"],s12_id=node["id"],proposal_id=None,
               previous_revision=node["parent"],major_change=True,change_ref="S12/"+node["id"])
    pcb.update(revision=node["version"],s12_id=node["id"],routes=node["routes"],layout_digest=None)
    for data in (sch,pcb):
        for k in ("visual","fixture_erc","auto_nc","readback_sha256","decision","evidence","review_ready","review"):
            data.pop(k,None)
    schematic(node,sch,items)
    return sch,pcb


def layout(node, record):
    need(record["outline"]==node["outline"] and record["holes"]==node["holes"]
         and record["native_positions"]==node["positions"],"板框、安装孔或位置被改动")
    for row in node["pin_map"]:
        need(record["parts"][row["ref"]]["pads"][row["new"]]==row["new_xy"],"变体焊盘位置不符")


def stamp(state, review, node):
    sch, wiring = state["schematic"], state["routing"]
    need(eligible(review) and review["data_kind"]==node["data_kind"]==sch["data_kind"]==wiring["data_kind"]
         and node["id"]==digest({k:v for k,v in node.items() if k!="id"})
         and sch["review_ready"] and wiring["review_ready"] and wiring["metrics"]["coverage_pct"]==100
         and sch["erc"]["violations"]==[] and sch["erc"]["errors"]==0
         and sch["handoff"]["pin_nets"]==node["pin_nets"] and sch["revision"]==node["version"]
         and wiring["handoff"]["M08"]["routes"]==node["routes"]
         and state["requirements_baseline"]==node["requirements_baseline"],"独立 ERC/DRC 或布线回归未通过")
    sources = review["handoff"]["M11"]["sources"]
    need(sources and review["pcb_uuid"]==wiring["handoff"]["M08"]["pcb_uuid"],"缺本版封存证据")
    if node["data_kind"]=="project":
        final = state["finishing"]["handoff"]["M09"]
        need(final["routing_digest"]==wiring["routing_digest"] and
             final["finish_digest"]==review["finish_digest"] and final["pcb_uuid"]==review["pcb_uuid"]
             and sch["handoff"]["part_codes"]=={ref:p["code"] for ref,p in node["parts"].items()},
             "回归与本版收尾记录或物料不符")
    return dict(id=node["id"],variant=node["variant"],version=node["version"],base=node["base_digest"],
                status=LABEL,erc=0,drc=0,metrics=wiring["metrics"],sources=digest(sources),
                evidence=digest([node["id"],sch["fingerprint"],wiring["routing_digest"],
                                 review["finish_digest"],sources,review["rounds"],review["erc"]]))


def release(state, request=None):
    node = (state.get("schematic",{}).get("handoff") or {}).get("S12")
    review = state["drc_review"]
    saved = (review.get("handoff") or {}).get("S12")
    if not node:
        need(not saved and not (request or {}).get("s12_id"),"缺变体身份")
        return None
    proof = stamp(state,review,node)
    if node["data_kind"]=="project":
        from s10 import guard
        guard(state)
    need(saved==proof,"变体回归证据失效")
    if request is not None:
        need(request.get("s12_id")==proof["id"] and request["version"]==proof["version"],
             "发布版本或变体不符")
        need(all(x.get("s12_id")==proof["id"] for x in request.get("other",{}).values()),
             "其他交付文件的变体不符")
        if "shell" in request["selections"]:
            need(state["enclosure"].get("s12_id")==proof["id"],"外壳来自其他变体")
    return proof


def compare_runs(nodes, states):
    rows, sources = {}, set()
    for state in states:
        row = release(state)
        need(row and row["variant"] in nodes and row["variant"] not in rows and
             row["id"]==nodes[row["variant"]]["id"] and row["sources"] not in sources,
             "重复、跨基线或复用同一份回归")
        sources.add(row["sources"])
        rows[row["variant"]]=row
    if states:
        need(set(rows)==set(nodes),"缺少独立变体回归")
    return rows


def report(nodes, rows):
    def cert(names):
        return "、".join(names) or "未指定"
    first = next(iter(nodes.values()))
    lines = ["# S12 变体差异与回归", "", f"{first['project']} · 共同基线 {first['parent']}",
             "合成案例，表中 ERC 和 DRC 仅为模拟结果。" if first["data_kind"]=="fixture" else "工程方案",
             "参数等同验证。实板验证尚未确认。", "",
             "变体 | 版本 | 温区 ℃ | 认证要求 | ERC / DRC | 布通率 / 过孔数",
             "---|---|---|---|---|---"]
    for key,n in nodes.items():
        r = rows.get(key)
        metrics = r["metrics"] if r else {}
        lines.append(" | ".join([n["profile"],n["version"],"～".join(map(str,n["temp_c"])),cert(n["qualification"]),
                                "0 / 0" if r else "待独立回归",
                                f"{metrics['coverage_pct']}% / {metrics['via_count']}" if r else "待核对"]))
    for key,n in nodes.items():
        lines += ["", "## "+n["profile"]+" · "+key, "", "变体指纹 "+n["id"], ""]
        if n["cost"]:
            lines += [f"同口径单板物料合计 {n['cost']['before']} → {n['cost']['after']} 元。",""]
        lines += ["位号 | 器件 | 封装 | 认证 | 风险", "---|---|---|---|---"]
        for ref,c in n["differences"].items():
            a,b = c["before"],c["after"]
            lines.append(f"{ref} | {a['mpn']} → {b['mpn']} | {a['package']} → {b['package']} | "
                         f"{cert(a['certifications'])} → {cert(b['certifications'])} | {'、'.join(c['risks'])}")
        lines += ["","### 关键参数与引脚",""]
        for ref,values in n["metrics"].items():
            for k in sorted(set(values["before"])|set(values["after"])):
                lines.append(f"- {ref} {k}　{values['before'].get(k,'待核')} → {values['after'].get(k,'待核')}")
        for ref,pool in n["comparisons"].items():
            for code,issues in pool.items():
                lines.append(f"- {ref} 候选 {code}　"+("、".join(issues) or "功能、关键参数与封装初筛通过"))
        for row in n["pin_map"]:
            lines.append(f"- {row['ref']} {row['role']}　{row['old']} → {row['new']}　网络 {row['net']}")
        lines += ["", "### 外围重算与局部走线", ""]
        for x in n["calculations"]:
            lines.append(f"- {x['ref']}　{x['formula']}。依据为 {x['basis']}。理想值 {x['ideal']:.6g} {x['unit']}，"
                         f"原值 {x['old']:g} → {x['selected']:g}。{x['rationale']}。"
                         f"目标 {x['target']:g} {x['metric']}，估算 {x['actual']:.6g}，偏差 {x['error_pct']:.3g}%。")
        for x in n["changes"]:
            lines.append(f"- {x['net']}　{x['pin']} 末段长度 {x['before_mm']:.5g} → {x['after_mm']:.5g} mm")
    return "\n".join(lines)+"\n"


def main():
    from tempfile import TemporaryDirectory
    from m13_runtime import write_session
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("request",type=Path)
    p.add_argument("--build",action="store_true")
    p.add_argument("--results",type=Path,nargs="+")
    p.add_argument("--drawing",type=Path)
    p.add_argument("--routing",type=Path)
    args = p.parse_args()
    path = args.request.resolve()
    req = read_json(path)
    parent = ROOT/("tests" if req["data_kind"]=="fixture" else "projects")
    need(bool(args.drawing)==bool(args.routing) and (not args.drawing or args.build and
         all(x.resolve().is_relative_to(parent) for x in (args.drawing,args.routing))),
         "M04 与 M07 源文件须配套放入同一类目录并使用 --build")
    need(path.is_relative_to(parent) and all(x.resolve().is_relative_to(parent) for x in args.results or []),
         "工程和案例目录须分离")
    if req["data_kind"]=="project" and req.get("cost_authorized"):
        need(read_json(ROOT/".eda-master/state.json")["cost_saving_mode"] is True,"未确认本任务成本范围")
    nodes = family(req)
    rows = compare_runs(nodes,[read_json(x) for x in args.results or []])
    summary = report(nodes,rows)
    if args.build:
        sources = [read_json(args.drawing),read_json(args.routing)] if args.drawing else []
        folder = path.parent/"variants"/digest([nodes,rows,sources])
        files = {"Review.md":summary}
        tree = {"project":req["project"],"base":req["base"]["version"],"branches":{},"regression":rows}
        for key, node in nodes.items():
            tree["branches"][key]={k:node[k] for k in ("parent","version","id","base_digest")}
            files[key+"/ECO.json"] = json.dumps(node,ensure_ascii=False,indent=2,allow_nan=False)+"\n"
            if sources:
                drafts=materialize(node,req["base"],*sources)
                for name,data in zip(("M04","M07"),drafts):
                    files[f"{key}/{name}.draft.json"]=json.dumps(data,ensure_ascii=False,indent=2)+"\n"
        files["Tree.json"]=json.dumps(tree,ensure_ascii=False,indent=2)+"\n"
        with write_session():
            folder.parent.mkdir(exist_ok=True)
            need(folder.parent.resolve().is_relative_to(parent),"输出目录越界")
            if folder.exists():
                need(all((folder/k).read_text(encoding="utf8")==v for k,v in files.items()),"已有版本文件被修改")
            else:
                with TemporaryDirectory(dir=folder.parent) as temp:
                    draft = Path(temp)/"tree"
                    for k,v in files.items():
                        f = draft/k
                        f.parent.mkdir(parents=True,exist_ok=True)
                        f.write_text(v,encoding="utf8",newline="\n")
                    draft.rename(folder)
        print(folder.relative_to(ROOT).as_posix())
    else:
        print(summary)


if __name__=="__main__":
    try:
        main()
    except (KeyError,ValueError,TypeError,AttributeError,ArithmeticError,OSError,IndexError) as exc:
        raise SystemExit("S12 暂停，请核对变体输入和工程基线。"+str(exc)) from exc
