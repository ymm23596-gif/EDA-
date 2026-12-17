"""CDFER / jlcparts 离线候选索引。无网络，无设计写入，不产生实时库存凭证。"""

import csv
import hashlib
import io
import re
from collections import defaultdict
from datetime import UTC, datetime

SOURCE = "https://cdfer.github.io/jlcpcb-parts-database/jlcpcb-components-basic-preferred.csv"


def normalize(value):
    return re.sub(r"\s+", "", value).casefold()


def code(raw):
    match = re.fullmatch(r"[Cc]?([1-9]\d*)", raw.strip())
    return "C" + match[1] if match else ""


def load_catalog(path):
    data = path.read_bytes()
    text = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    required = {
        "lcsc",
        "mfr",
        "package",
        "manufacturer",
        "stock",
        "library_type",
        "preferred",
        "present",
        "fetched_at",
        "Min Order Qty",
        "Attrition Qty",
        "Assembly Process",
    }
    try:
        columns = reader.fieldnames or []
    except csv.Error as exc:
        raise ValueError("零件表表头解析失败") from exc
    if not required.issubset(columns) or len(columns) != len(set(columns)):
        raise ValueError("CDFER CSV 表头缺失或重复")
    groups = defaultdict(list)
    models = defaultdict(set)
    count = 0
    try:
        for row in reader:
            count += 1
            key = code(row["lcsc"] or "")
            if (
                not key
                or None in row
                or None in row.values()
                or not row["mfr"].strip()
                or not row["package"].strip()
            ):
                raise ValueError("零件行缺少料号、型号或封装")

            def integer(field, minimum=0, maximum=10**15, row=row):
                s = row[field].strip()
                if not s.isascii() or not s.isdigit() or not minimum <= int(s) <= maximum:
                    raise ValueError(f"{field} 数值无效")
                return int(s)

            library = {"base": "基础库", "expand": "扩展库"}.get(row["library_type"])
            if not library:
                raise ValueError("无法识别库类型")
            stamp = integer("fetched_at", 1, 253402300799)
            item = {
                "code": key,
                "mpn": row["mfr"],
                "manufacturer": row["manufacturer"],
                "package": row["package"],
                "library": library,
                "preferred": bool(integer("preferred", 0, 1)),
                "listed": bool(integer("present", 0, 1)),
                "snapshot_stock": integer("stock"),
                "captured_utc": datetime.fromtimestamp(stamp, tz=UTC).isoformat(),
                "assembly": row["Assembly Process"],
                "snapshot_moq": integer("Min Order Qty") or None,
                "attrition": integer("Attrition Qty"),
            }
            if item not in groups[key]:
                groups[key].append(item)
            models[normalize(item["mpn"])].add(key)
    except (csv.Error, ValueError, OverflowError, OSError) as exc:
        raise ValueError(f"零件表第 {reader.line_num} 行异常，{exc}") from exc
    if not count:
        raise ValueError("零件表为空")
    summary = {
        "source": SOURCE,
        "sha256": hashlib.sha256(data).hexdigest(),
        "rows": count,
        "codes": len(groups),
        "ambiguous_codes": sum(len(v) > 1 for v in groups.values()),
        "notice": "离线快照，仅用于候选筛查。未收录不表示缺货，实时库存和 MOQ 仍由 M02、S8 核验。",
    }
    return groups, models, summary


def search(catalog, query, *, package=None, needed=None, mpn=None):
    groups, models, _ = catalog
    if not isinstance(query, str) or not query.strip():
        raise ValueError("缺少料号或型号")
    if needed is not None and (type(needed) is not int or needed <= 0):
        raise ValueError("需求量须为正整数")
    keys = {code(query)} if code(query) else models.get(normalize(query), set())
    matches = []
    for key in sorted(keys):
        for item in groups.get(key, []):
            flags = []
            if len(groups[key]) > 1:
                flags.append("同料号存在多条记录，请核对工艺与订购条件")
            if not item["listed"]:
                flags.append("快照标为未列出")
            if package and normalize(item["package"]) != normalize(package):
                flags.append("封装文字不一致，核对尺寸和焊盘")
            if mpn and normalize(item["mpn"]) != normalize(mpn):
                flags.append("型号不一致")
            if item["snapshot_moq"] is None:
                flags.append("快照 MOQ 为零，按未知处理")
            if needed:
                if item["snapshot_stock"] < max(needed, item["snapshot_moq"] or 0):
                    flags.append("快照库存不足")
                if item["snapshot_moq"] and item["snapshot_moq"] > needed:
                    flags.append("快照 MOQ 高于需求")
            matches.append(dict(item, checks=flags))
    matches.sort(
        key=lambda x: (not x["listed"], x["library"] != "基础库", not x["preferred"], x["code"])
    )
    return {
        "query": query,
        "needed": needed,
        "candidates": matches,
        "status": "待核对" if matches else "快照未收录",
    }


def screen(path, plan=None, query=None, needed=None, package=None):
    catalog = load_catalog(path)
    if plan is None:
        items = [search(catalog, query, package=package, needed=needed)]
    else:
        if type(plan["boards"]) is not int or plan["boards"] <= 0 or not plan["parts"]:
            raise ValueError("方案需包含正整数板数及器件")
        items = []
        for part in plan["parts"]:
            qty = part["quantity"]
            if type(qty) is not int or qty <= 0:
                raise ValueError("元件数量须为正整数")
            items.append(
                search(
                    catalog,
                    part["code"],
                    mpn=part["mpn"],
                    package=part["package"],
                    needed=qty * plan["boards"],
                )
            )
    return {"catalog": catalog[2], "items": items, "inventory_verified": False}


def screen_bom(path, data, boards):
    """以明确的料号汇总。未知装配状态单列，每种贴装工艺独立估算。"""
    from parts_table import FIT, SKIP, read_bom

    if type(boards) is not int or boards < 1:
        raise ValueError("板数必须为正整数")
    parts = read_bom(data)
    catalog = load_catalog(path)
    groups = defaultdict(list)
    pending = []
    excluded = []
    for part in parts.values():
        mark = part["dnp"].casefold()
        key = code(part["code"])
        if mark in SKIP:
            excluded.append(part["ref"])
        elif mark not in FIT or not key:
            reason = "不装标记待确认" if mark not in FIT else "缺少有效的立创料号"
            pending.append(dict(part, reason=reason))
        else:
            groups[key].append(part)

    items = []
    for key, rows in sorted(groups.items()):
        checks = []

        def unique(field, label, rows=rows, checks=checks):
            found = {p[field]: p[field] for p in rows if p[field]}
            if len(found) > 1:
                checks.append(f"同料号{label}冲突")
                return None
            if field != "value" and any(not p[field] for p in rows):
                checks.append(f"部分位号缺少{label}")
            return next(iter(found.values()), None)

        mpn = unique("mpn", "型号")
        package = unique("package", "封装")
        unique("value", "标称值")
        needed = boards * len(rows)
        row = search(catalog, key, mpn=mpn, package=package, needed=needed)
        if not row["candidates"]:
            checks.append("快照未收录")
        for item in row["candidates"]:
            # 快照损耗按每个料号每批一次估算，未知 MOQ 仅提供需求下界。
            lower = max(needed + item["attrition"], item["snapshot_moq"] or 0)
            gap = max(0, lower - item["snapshot_stock"])
            item.update(minimum_estimate=lower, shortfall_lower_bound=gap)
            if gap and "快照库存不足" not in item["checks"]:
                item["checks"].append("计入损耗后快照库存不足")
        items.append(
            dict(row, per_board=len(rows), refs=[p["ref"] for p in rows], parts=rows, checks=checks)
        )
    assigned = sum(len(x) for x in groups.values())
    return {
        "catalog": catalog[2],
        "bom_sha256": hashlib.sha256(data).hexdigest(),
        "boards": boards,
        "summary": {
            "total_refs": len(parts),
            "grouped_refs": assigned,
            "grouped_units": assigned * boards,
            "codes": len(items),
            "excluded": len(excluded),
            "pending": len(pending),
        },
        "excluded": excluded,
        "pending": pending,
        "items": items,
        "inventory_verified": False,
        "basis": "只汇总料号与装配状态明确的位号。按每料号每批计一次快照损耗，与 MOQ 取较大值。工艺分列，未知 MOQ 只估下界。冲突项需复核，不可据此下单。",
    }
