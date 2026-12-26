"""复核 M02 选型与研读证据，生成逐脚追溯表、绘图要点和布局约束。"""

import argparse
from datetime import datetime, timezone
import hashlib
import controller
import json
from pathlib import Path
import sqlite3
import sys

from m01 import knowledge
import task_mode
from m02 import ROOT, proposal_id, read_json, reading_level, review, text_value, timestamp


TOPICS = ("引脚定义", "电气特性", "官方推荐外围电路", "去耦与电源完整性",
          "布局摆位约束", "未用引脚处理", "工况曲线")
SOURCES = ("用户PDF", "内置库", "官网", "网络检索")


def pdf_pages(path, pages):
    """逐页读取本地手册，保留文件指纹。原图、表格与扫描页仍需看原页。"""
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError as exc:
        raise ValueError("PDF 查页需在当前 Python 环境安装 pypdf") from exc
    if path.suffix.lower() != ".pdf":
        raise ValueError("请指定 PDF 手册")
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        stream.seek(0)
        try:
            pdf = PdfReader(stream)
            total = len(pdf.pages)
            if any(page < 1 or page > total for page in pages):
                raise ValueError(f"手册共 {total} 页，页码从 1 开始")
            extracted = []
            for page in pages:
                text = (pdf.pages[page - 1].extract_text() or "").strip()
                extracted.append({"page": page, "text": text, "has_text": bool(text)})
        except PyPdfError as exc:
            raise ValueError(f"手册解析失败：{exc}") from exc
    return {"sha256": digest.hexdigest(), "total_pages": total, "pages": extracted,
            "scope": "只提取文字，表格、曲线、典型电路和扫描页须对照原页核读"}


def trace_pins(part, record):
    pins = part.get("pins", {})
    spec = pins.get("datasheet", {})
    symbol = pins.get("symbol", {})
    pads = pins.get("pads", [])
    expected = record.get("datasheet_types", {})
    actual = record.get("symbol_types", {})
    numbers = set(spec).union(symbol, pads, expected, actual)
    rows = []
    for number in sorted(numbers):
        ok = (text_value(number) and text_value(spec.get(number))
              and spec[number] == symbol.get(number)
              and text_value(expected.get(number)) and expected[number] == actual.get(number)
              and pads.count(number) == 1)
        rows.append({"number": number, "datasheet_name": spec.get(number),
                     "symbol_name": symbol.get(number), "datasheet_type": expected.get(number),
                     "symbol_type": actual.get(number), "pad_count": pads.count(number), "ok": ok})
    return rows


def check_manual(part, record, teaching, errors):
    sources = record.get("sources", {})
    source = next((key for key in SOURCES if key in sources), None)
    if source is None:
        errors.append("缺少手册来源")
        return None
    doc = sources[source]
    if not text_value(doc.get("ref")) or doc.get("ref") != part.get("datasheet_ref"):
        errors.append("最高优先级手册与选型引用不一致，需回查版本")
    if not text_value(doc.get("revision")):
        errors.append("缺少手册版本")
    if source == "网络检索" and not text_value(doc.get("scope")):
        errors.append("网络资料须声明证明边界")
    if "total_pages" in doc or "read_ranges" in record:
        total=doc.get("total_pages")
        ranges=record.get("read_ranges")
        end=0
        if type(total) is not int or total<1 or not isinstance(ranges,list):
            errors.append("手册缺少有效总页数或研读范围")
        else:
            for pair in ranges:
                if (not isinstance(pair,list) or len(pair)!=2 or any(type(n) is not int for n in pair)
                        or not 1<=pair[0]<=end+1 or not pair[0]<=pair[1]<=total):
                    errors.append(f"研读范围不连续或越界，请从第 {end+1} 页核对")
                    break
                end=max(end,pair[1])
            if end<total:
                errors.append(f"研读范围未覆盖第 {end+1} 至 {total} 页")
            for topic, note in record.get("notes",{}).items():
                if "page" in note and (type(note["page"]) is not int or not 1<=note["page"]<=total):
                    errors.append(f"{topic} 引用页超出手册范围")
    if record.get("read_complete") is not True:
        errors.append("手册未读完")
    notes = record.get("notes", {})
    for topic in TOPICS:
        note = notes.get(topic, {})
        if not text_value(note.get("location")) or not text_value(note.get("finding")):
            errors.append(f"{topic} 缺少结论或页码、章节定位")
    if not text_value(record.get("summary")):
        errors.append("缺少器件要点摘要")
    if teaching and not text_value(record.get("page_guide")):
        errors.append("陪练模式需说明如何定位关键页与典型电路")
    return {"code": part["code"], "mpn": part["mpn"], "source": source,
            "ref": doc.get("ref"), "revision": doc.get("revision"), "scope": doc.get("scope"),
            **({"total_pages":doc["total_pages"],"read_ranges":record.get("read_ranges")} if "total_pages" in doc else {})}


def check_parameters(part, record, level, errors):
    if record.get("parameters_ok") is not True:
        errors.append("参数适用性未确认")
    if level == "快速核对":
        checks = record.get("quick_checks", {})
        for key in ("耐压", "电流", "压差", "封装"):
            if not text_value(checks.get(key)):
                errors.append(f"缺少{key}核对记录")
        if str(checks.get("封装", "")).strip().upper() != part["package"].strip().upper():
            errors.append("核对封装与选型不一致")


def assess(context, plan, evidence, now):
    if plan["data_kind"] != evidence["data_kind"]:
        raise ValueError("方案与研读材料的数据类别不一致")
    from s8 import baseline as supply_baseline
    selected = review(context, plan, now)
    proposal = selected["proposal_id"]
    if evidence.get("proposal_id") != proposal:
        raise ValueError("研读材料与当前 M02 方案版本不一致")
    records = evidence["records"]
    if not isinstance(records, dict):
        raise ValueError("records 必须按采购料号索引")
    issues = list(selected["issues"])
    if not selected["review_ready"]:
        issues.append("M02 方案尚未通过复核或确认")
    required = {m["code"] for m in selected["handoff"]["required_manuals"]}
    required.update(m["code"] for m in context.get("selection", {}).get("required_manuals", []))
    unknown = required - {part["code"] for part in plan["parts"]}
    if unknown:
        issues.append("交接必读料号未出现在方案中：" + "、".join(sorted(unknown)))
    extra = set(records) - {p["code"] for p in plan["parts"]}
    if extra:
        issues.append("存在选型外的研读记录：" + "、".join(sorted(extra)))
    teaching = "边教边做" in context["collaboration_mode"]
    from s11 import required as needs_factory, reconcile
    trace, manuals, summaries, rules, libraries = {}, [], {}, [], {}
    for part in plan["parts"]:
        code = part["code"]
        level = "必读" if code in required else reading_level(part)
        record = records.get(code, {})
        identity_ok = (record.get("mpn") == part["mpn"]
                       and record.get("editor_ref") == part.get("editor_ref")
                       and record.get("package") == part["package"].strip().upper())
        if not identity_ok:
            issues.append(f"{code} 缺少记录或型号、封装、库版本与 M02 不符")
        rows = trace_pins(part, record)
        failed = [row["number"] for row in rows if not row["ok"]]
        library_ok = identity_ok and bool(rows) and not failed
        trace[code] = {"level": level, "editor_ref": part.get("editor_ref"),
                       "ok": library_ok, "pins": rows}
        if not library_ok:
            issues.append(f"{code} 库校验未通过，核对引脚 {'、'.join(failed)}，修正入库后重新验证")
        errors = []
        if needs_factory(part) or "s11" in record:
            try:
                libraries[code] = reconcile(part, record, plan["data_kind"])
            except (KeyError, ValueError, OSError, TypeError, AttributeError, ArithmeticError, IndexError) as exc:
                errors.append(f"S11 待复核，禁止入库。{exc}")
                trace[code]["ok"] = False
        if code in required:
            manual = check_manual(part, record, teaching, errors)
            if identity_ok and not errors:
                manuals.append(manual)
                summary = {"mpn": part["mpn"], "summary": record["summary"], "document":manual}
                if "mcu" in record:
                    summary["mcu"] = record["mcu"]
                if context["rigor_level"] != "L1":
                    summary["notes"] = record["notes"]
                if teaching:
                    summary["page_guide"] = record["page_guide"]
                summaries[code] = summary
                constraint = record["notes"]["布局摆位约束"]
                rules.append({"code": code, "mandatory": True, "ref": manual["ref"],
                              "location": constraint["location"], "rule": constraint["finding"]})
        else:
            check_parameters(part, record, level, errors)
        issues.extend(f"{code} {error}" for error in errors)

    from schematic_style import question
    ready = not issues and len(manuals) == len(required) and bool(trace)
    return {
        "data_kind": plan["data_kind"], "proposal_id": proposal, "review_ready": ready,
        "required": sorted(required), "completed": len(manuals),
        "datasheets_read": manuals, "library_checks": trace, "issues": issues,
        **(({"drawing_choice":"随便"} if task_mode.active() else {"drawing_question": question()}) if ready and plan["data_kind"] == "project" else {}),
        "handoff": {"M04": summaries, "M05": rules,
                    **({"S12": selected["S12"]} if selected.get("S12") else {}),
                    **({"S13": selected["S13"]} if selected.get("S13") else {}),
                    **({"S11": libraries} if libraries else {}),
                    **({"S8": supply_baseline(selected, plan)} if selected.get("S8") else {})} if ready else None,
    }


def store_notes(root, result, records):
    """只有通过复核的项目证据可以进入个人库，完整保存 L1 的原始要点。"""
    if result["data_kind"] != "project" or not result["review_ready"]:
        return
    existing = {row["content"] for row in knowledge(root, "list", "knowledge")}
    for manual in result["datasheets_read"]:
        record = records[manual["code"]]
        entry = {"module": "M03", "mpn": manual["mpn"], "package": record["package"],
                 "source": manual, "notes": record["notes"], "summary": record["summary"]}
        content = json.dumps(entry, ensure_ascii=False, sort_keys=True)
        if content not in existing:
            knowledge(root, "add", "knowledge", content=content)
            existing.add(content)


def recall(root, mpn):
    matches = []
    for row in knowledge(root, "list", "knowledge"):
        try:
            entry = controller.loads(row["content"])
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("module") == "M03" and entry.get("mpn") == mpn:
            matches.append(entry)
    return matches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, nargs="?")
    parser.add_argument("evidence", type=Path, nargs="?")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--example", action="store_true", help="只读验证独立案例")
    modes.add_argument("--recall", metavar="MPN", help="按完整型号调取已存手册要点")
    modes.add_argument("--pdf", type=Path, help="本地 PDF 手册")
    parser.add_argument("--pages", type=int, nargs="+", help="待核读的 PDF 物理页码，从 1 开始")
    from workflow import arguments, record as record_stage
    args = arguments(parser)
    if args.pdf:
        if not args.pages:
            parser.error("请用 --pages 指定要核读的页码")
        print(json.dumps(pdf_pages(args.pdf, args.pages), ensure_ascii=False, indent=2))
        return 0
    if args.pages:
        parser.error("--pages 与 --pdf 配合使用")
    if args.recall:
        print(json.dumps(recall(ROOT, args.recall), ensure_ascii=False, indent=2))
        return 0
    context = read_json(ROOT / ".eda-master/state.json")
    selection = context["selection"]
    if not args.example and not (context["requirements_baseline"] and selection.get("confirmed_id")):
        print(json.dumps({"stage": "等待 M02 工程选型确认", "review_ready": False,
                          "handoff": None}, ensure_ascii=False))
        return 2 if args.plan or args.evidence else 0
    if not args.plan or not args.evidence:
        parser.error("请同时提供 M02 选型输入和 M03 研读记录")
    plan, evidence = read_json(args.plan), read_json(args.evidence)
    if args.example:
        if plan["data_kind"] != "fixture":
            raise ValueError("样例模式只接受 fixture")
        context = plan["example_context"]
        now = timestamp(plan["example_time"])
    else:
        expected = proposal_id(context,plan)
        if (plan["data_kind"] != "project" or selection["confirmed_id"] != expected
                or (not selection.get("automatic_confirmation") and plan.get("confirmed_id") != expected)):
            raise ValueError("项目输入必须对应状态中已确认的 M02 版本")
        now = datetime.now(timezone.utc)
    result = assess(context, plan, evidence, now)
    if args.record_state:
        record_stage(ROOT, context, 3, result)
    store_notes(ROOT, result, evidence["records"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["review_ready"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, sqlite3.Error) as exc:
        print(f"M03 输入或证据格式有误：{exc}", file=sys.stderr)
        sys.exit(1)
