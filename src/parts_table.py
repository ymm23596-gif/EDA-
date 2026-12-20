"""M02、M11、M18 共享的只读表格解析。保留原始列供导出。"""

import csv
import io
import re

REFS = ("designator", "reference", "references", "ref", "位号", "元件位号")
PKG = ("package", "footprint", "封装")
CODE = (
    "lcsc",
    "lcsc part #",
    "lcsc part",
    "jlcpcb part #",
    "supplier part",
    "supplier part number",
    "立创商城编号",
    "供应商编号",
    "物料编码",
    "料号",
)
MODEL = ("mpn", "manufacturer part", "manufacturer part number", "制造商型号", "型号", "model")
VALUE = ("value", "val", "值", "comment", "名称", "name")
QTY = ("quantity", "qty", "数量")
DNP = ("dnp", "do not populate", "不装", "不贴")
SKIP = {"1", "true", "yes", "是", "dnp", "不装", "不贴"}
FIT = {"", "0", "false", "no", "否", "装", "贴"}


def decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("gb18030")


def records(data):
    text = decode(data)
    if not text.strip() or "\0" in text:
        raise ValueError("表格为空或编码不明")
    first = text.splitlines()[0]
    sep = max(("\t", ",", ";"), key=first.count)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=sep, strict=True)
    try:
        header = next(reader)
        keys = [x.strip().casefold() for x in header]
        if len(keys) < 2 or len(set(keys)) != len(keys) or "" in keys:
            raise ValueError("表头缺列、为空或重复")
        yield header
        count = 0
        for row in reader:
            if not row:
                continue
            if len(row) != len(keys):
                raise ValueError(f"第 {reader.line_num} 行列数不一致")
            count += 1
            yield row
        if not count:
            raise ValueError("表格没有记录")
    except csv.Error as exc:
        raise ValueError(f"第 {reader.line_num} 行 CSV 格式异常") from exc


def table(data):
    rows = records(data)
    header = [x.strip().casefold() for x in next(rows)]
    for row in rows:
        yield dict(zip(header, (v.strip() for v in row)))


def field(row, keys):
    values = {k: row[k] for k in keys if row.get(k)}
    # Value、Comment、Name 常同时存在，作为回退字段，不视作互斥别名。
    if keys != VALUE and len(set(values.values())) > 1:
        raise ValueError("同义列取值冲突 " + " / ".join(values))
    return next(iter(values.values()), "")


def add(items, ref, item):
    if (
        not isinstance(ref, str)
        or not re.fullmatch(r"[\w.+#/-]{1,96}", ref)
        or ref.casefold() in items
    ):
        raise ValueError(f"无效或重复位号 {ref}")
    items[ref.casefold()] = dict(item, ref=ref)


def bom_groups(data):
    for r in table(data):
        label = field(r, REFS)
        refs = re.split(r"[,，;；、\s]+", label)
        if not all(refs):
            raise ValueError("BOM 缺少位号")
        yield {
            "refs": refs,
            "label": label,
            "qty": field(r, QTY),
            "value": field(r, VALUE),
            "mpn": field(r, MODEL),
            "package": field(r, PKG),
            "code": field(r, CODE),
            "dnp": field(r, DNP),
        }


def read_bom(data):
    parts = {}
    for group in bom_groups(data):
        refs = group.pop("refs")
        qty = group.pop("qty")
        group.pop("label")
        if qty and (not qty.isdecimal() or int(qty) != len(refs)):
            raise ValueError("BOM 数量与位号数量不一致 " + str(refs[:4]))
        for ref in refs:
            add(parts, ref, group)
    return parts


def compare_pins(schematic, pcb):
    """逐脚核对原生网名。仅返回差异计数，不公开项目网络或料号。"""

    def endpoints(pins):
        return {(ref, pin): net for ref, row in pins.items() for pin, net in row.items()}

    left, right = endpoints(schematic), endpoints(pcb)
    return {
        "schematic_only": len(left.keys() - right.keys()),
        "pcb_only": len(right.keys() - left.keys()),
        "net_mismatch": sum(left[k] != right[k] for k in left.keys() & right.keys()),
    }
