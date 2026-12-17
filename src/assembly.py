"""装配资料只读核对与版本对比。仅以位号为对应键，不靠相近位置猜测器件。"""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sys
from pathlib import Path

from controller import loads
from m18_facts import net_map

ROOT = Path(__file__).resolve().parents[1]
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
SIDE = {
    "top": "F",
    "t": "F",
    "f": "F",
    "toplayer": "F",
    "顶层": "F",
    "bottom": "B",
    "b": "B",
    "bottomlayer": "B",
    "底层": "B",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("gb18030")


def table(data):
    text = decode(data)
    if not text.strip() or "\0" in text:
        raise ValueError("表格为空或编码不明")
    first = text.splitlines()[0]
    sep = max(("\t", ",", ";"), key=first.count)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=sep, strict=True)
    header = [s.strip().casefold() for s in next(reader)]
    if len(header) != len(set(header)) or "" in header:
        raise ValueError("列名为空或重复")
    count = 0
    for row in reader:
        if not row:
            continue
        if len(row) != len(header):
            raise ValueError(f"第 {reader.line_num} 行列数不一致")
        count += 1
        yield dict(zip(header, (cell.strip() for cell in row)))
    if not count:
        raise ValueError("表格没有记录")


def field(row, keys):
    return next((row[k] for k in keys if row.get(k)), "")


def add(items, ref, item):
    if (
        not isinstance(ref, str)
        or not re.fullmatch(r"[\w.+#/-]{1,96}", ref)
        or ref.casefold() in items
    ):
        raise ValueError(f"无效或重复位号 {ref}")
    items[ref.casefold()] = dict(item, ref=ref)


def number(s, unit=""):
    if type(s) not in (int, float, str):
        raise ValueError("坐标或角度缺失")
    value = str(s).strip().lower()
    if unit:
        value = value.removesuffix(unit)
    if not re.fullmatch(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?", value.strip()):
        raise ValueError("数值或单位无效，仅支持毫米坐标和角度")
    v = float(value)
    if not math.isfinite(v) or abs(v) > 1e7:
        raise ValueError("坐标或角度超范围")
    return v


def read_pair(bom, cpl):
    parts, placements = {}, {}
    for r in table(bom):
        refs = re.split(r"[,，;；、\s]+", field(r, REFS))
        qty = field(r, ("quantity", "qty", "数量"))
        if qty and (not qty.isdigit() or int(qty) != len(refs)):
            raise ValueError("BOM 数量与位号数量不一致 " + str(refs[:4]))
        for ref in refs:
            add(
                parts,
                ref,
                {
                    "value": field(r, VALUE),
                    "mpn": field(r, MODEL),
                    "package": field(r, PKG),
                    "code": field(r, CODE),
                    "dnp": field(r, ("dnp", "do not populate", "不装", "不贴")),
                },
            )
    for r in table(cpl):
        ref = field(r, REFS)
        side = SIDE.get(
            field(r, ("layer", "side", "层", "板面", "所在层")).replace(" ", "").casefold()
        )
        if not side:
            raise ValueError(f"{ref} 未识别顶底层")

        def coord(axis, r=r):
            return number(
                field(
                    r,
                    (
                        f"mid {axis}",
                        f"{axis}(mm)",
                        f"{axis} (mm)",
                        f"mid {axis}(mm)",
                        f"mid {axis} (mm)",
                        f"center {axis}",
                        f"中心{axis}(mm)",
                        f"中心{axis}",
                        axis,
                    ),
                ),
                "mm",
            )

        add(
            placements,
            ref,
            {
                "x": coord("x"),
                "y": coord("y"),
                "side": side,
                "angle": number(
                    field(r, ("rotation", "rotation(°)", "angle", "旋转", "角度", "旋转角度")), "°"
                )
                % 360,
                "package": field(r, PKG),
                "code": field(r, CODE),
                "value": field(r, VALUE),
                "mpn": field(r, MODEL),
            },
        )
    rows = {}
    for key in sorted(parts.keys() | placements.keys()):
        b, p = parts.get(key, {}), placements.get(key, {})
        issues = []
        if not b:
            issues.append("仅坐标表")
        if not p:
            issues.append("仅 BOM")
        if b.get("dnp", "").casefold() in ("1", "true", "yes", "是", "dnp", "不装", "不贴") and p:
            issues.append("不装标记与坐标并存")
        item = {k: v for k, v in p.items()}
        for k, label in [
            ("ref", "位号大小写"),
            ("package", "封装"),
            ("code", "料号"),
            ("mpn", "型号"),
            ("value", "标称值"),
        ]:
            if b.get(k) and p.get(k) and b[k] != p[k]:
                issues.append(f"{label}不一致 · BOM {b[k]} / CPL {p[k]}")
            item[k] = b.get(k) or p.get(k, "")
        item.update(dnp=b.get("dnp", ""), issues=issues)
        rows[key] = item
    return {"format": "BOM/CPL", "hashes": {"bom": sha(bom), "position": sha(cpl)}, "rows": rows}


def read_ibom(raw):
    """只消费 Generic JSON PCB v1 中用于装配定位的字段，保留原始坐标方向。"""
    obj = loads(raw.decode("utf-8-sig"))
    if type(obj["spec_version"]) is not int or obj["spec_version"] != 1:
        raise ValueError("仅支持 InteractiveHtmlBom Generic JSON v1")
    parts = obj["components"]
    footprints = obj["pcbdata"]["footprints"]
    if not parts or len(parts) != len(footprints):
        raise ValueError("器件与封装数不符")
    rows = {}
    for c, f in zip(parts, footprints):
        ref = c["ref"]
        if ref != f["ref"] or c["layer"] != f["layer"] or c["layer"] not in ("F", "B"):
            raise ValueError("iBOM 位号、顺序或板面不一致")
        x, y = f["center"]
        extra = {k.casefold(): v for k, v in c.get("extra_fields", {}).items()}
        item = {
            "value": c["val"],
            "package": c["footprint"],
            "code": field(extra, CODE),
            "mpn": field(extra, MODEL),
            "dnp": field(extra, ("dnp",)),
        }
        if not all(isinstance(x, str) for x in item.values()):
            raise ValueError("iBOM 物料属性必须是文本")
        add(
            rows,
            ref,
            dict(
                item,
                x=number(x),
                y=number(y),
                angle=number(f["bbox"]["angle"]) % 360,
                side=c["layer"],
                issues=[],
            ),
        )
    return {"format": "InteractiveHtmlBom v1", "hashes": {"ibom": sha(raw)}, "rows": rows}


def with_nets(snapshot, data):
    text = decode(data)
    pins = net_map(loads(text) if text.lstrip().startswith("{") else text)
    for ref, table in pins.items():
        item = snapshot["rows"].get(ref.casefold())
        if not item or item["ref"] != ref:
            raise ValueError(f"网表与装配位号不一致 {ref}")
        item["pins"] = table
    for item in snapshot["rows"].values():
        if not item.get("pins"):
            item["issues"].append("网表未找到引脚")
    snapshot["hashes"]["netlist"] = sha(data)
    return snapshot


def read_release(folder):
    """历史发布仅核对本次使用的两份 CSV，不能用当前设计指纹验证旧工程。"""
    folder = folder.resolve()
    if not folder.is_dir():
        raise ValueError("找不到发布目录")
    path = folder / "Manifest.json"
    if path.is_symlink():
        raise ValueError("清单不可链接到其他文件")
    data = path.read_bytes()
    record = loads(data.decode("utf-8-sig"))
    if (
        not {"bom", "position"} <= set(record["selections"])
        or record["data_kind"] not in ("fixture", "project")
        or not isinstance(record["pcb_uuid"], str)
        or not record["pcb_uuid"].strip()
    ):
        raise ValueError("发布包缺少板号、BOM 或坐标")

    def extract(suffix):
        matches = [item for item in record["files"] if item["name"].endswith("_" + suffix)]
        if len(matches) != 1:
            raise ValueError("发布包中缺少或重复 " + suffix)
        item = matches[0]
        name = item["name"]
        target = folder / name
        if (
            not re.fullmatch(r"[a-zA-Z0-9_.-]+", name)
            or target.is_symlink()
            or not target.is_file()
            or target.resolve().parent != folder
            or any(record[k] != item[k] for k in ("version", "timestamp"))
        ):
            raise ValueError("发布包路径或版本无效")
        content = target.read_bytes()
        if (
            sha(content) != item["sha256"]
            or type(item["bytes"]) is not int
            or len(content) != item["bytes"]
        ):
            raise ValueError("装配资料与清单不一致")
        return name.removesuffix(suffix), content

    prefix, bom = extract("Bom.csv")
    other, position = extract("Position.csv")
    if prefix != other:
        raise ValueError("BOM 与坐标文件不同批次")
    snap = read_pair(bom, position)
    snap["hashes"]["manifest"] = sha(data)
    snap["identity"] = {
        k: record[k] for k in ("pcb_uuid", "data_kind", "version", "revision", "timestamp")
    }
    snap["identity"]["variant"] = (record.get("S12") or {}).get("variant")
    return snap


def review(current, base=None, xy=0.05, angle=1.0):
    if not math.isfinite(xy) or not math.isfinite(angle) or xy < 0 or not 0 <= angle <= 180:
        raise ValueError("容差无效")
    if base and (
        base["format"] != current["format"] or base["hashes"].keys() != current["hashes"].keys()
    ):
        raise ValueError("两版输入格式和网表范围必须相同")
    provenance = {}
    if "identity" in current:
        if base and any(
            base["identity"][k] != current["identity"][k]
            for k in ("pcb_uuid", "data_kind", "variant")
        ):
            raise ValueError("不可跨板、跨变体或混用合成与真实发布包")
        provenance["release"] = current["identity"]
        provenance["old_release"] = base and base["identity"]
    changes = []
    before = base["rows"] if base else {}
    after = current["rows"]
    pending = [
        {"version": label, "ref": item["ref"], "issues": item["issues"]}
        for label, rows in (("旧版", before), ("本版", after))
        for item in rows.values()
        if item["issues"]
    ]
    if base:
        for key in sorted(after.keys() | before.keys()):
            old, new = before.get(key), after.get(key)
            diff = []
            if not old or not new:
                diff.append("新增" if new else "移除")
            else:
                for k, label in [
                    ("ref", "位号"),
                    ("value", "标称值"),
                    ("code", "料号"),
                    ("mpn", "型号"),
                    ("package", "封装"),
                    ("side", "板面"),
                    ("dnp", "不装标记"),
                ]:
                    if old.get(k) != new.get(k):
                        diff.append(label)
                if "x" in old and "x" in new:
                    if any(abs(new[a] - old[a]) > xy + 1e-10 for a in ("x", "y")):
                        diff.append("坐标")
                    if abs((new["angle"] - old["angle"] + 180) % 360 - 180) > angle + 1e-10:
                        diff.append("旋转")
                for pin in sorted(old.get("pins", {}).keys() | new.get("pins", {}).keys()):
                    if old.get("pins", {}).get(pin) != new.get("pins", {}).get(pin):
                        diff.append("引脚 " + pin)
            if diff:
                high = any(
                    k in ("移除", "板面", "封装", "料号", "不装标记", "型号") or k.startswith("引脚 ")
                    for k in diff
                )
                changes.append(
                    {
                        "ref": (new or old)["ref"],
                        "fields": diff,
                        "priority": "优先复核" if high else "常规复核",
                        "before": old,
                        "after": new,
                    }
                )
    return {
        **provenance,
        "schema": 1,
        "source": current["format"],
        "hashes": current["hashes"],
        "baseline": base and base["hashes"],
        "tolerance": {"axis_mm": xy, "degrees": angle},
        "count": len(after),
        "pending": pending,
        "changes": changes,
        "status": "待复核"
        if changes or pending
        else "本次对照未发现差异"
        if base
        else "已完成位号对照",
        "scope": "仅核对输入字段。未验证焊盘、实际极性、坐标原点、铜层或量产条件。",
    }


def release_map(bom, position, title):
    from assembly_view import render

    snap = read_pair(bom, position)
    report = review(snap)
    return render(snap, report, title), report


def verify_map(folder, manifest):
    meta = manifest.get("assembly_map")
    if "assembly_map" not in manifest["selections"]:
        if meta is not None:
            raise ValueError("未选装配核对图")
        return
    if not meta or not {"bom", "position"} <= set(manifest["selections"]):
        raise ValueError("装配核对图未登记或缺失同版生产资料")
    names = {f["name"] for f in manifest["files"]}
    prefix = meta["prefix"]
    expected = {prefix + s for s in ("Bom.csv", "Position.csv", "AssemblyMap.html")}
    if not expected <= names:
        raise ValueError("装配核对图与发布文件未对应")
    snap = read_pair(
        (folder / (prefix + "Bom.csv")).read_bytes(),
        (folder / (prefix + "Position.csv")).read_bytes(),
    )
    text = (folder / (prefix + "AssemblyMap.html")).read_text(encoding="utf8")
    m = re.search(r'<script id="payload" type="application/json">(.*?)</script>', text, re.DOTALL)
    if not m:
        raise ValueError("装配图缺少结构化数据")
    payload = loads(m[1])
    report = review(snap)
    if (
        meta["report"] != report
        or payload.get("report") != report
        or payload.get("items") != list(snap["rows"].values())
        or payload.get("title") != map_title(manifest)
    ):
        raise ValueError("装配图与同批 BOM、坐标或版本不一致")


def map_title(manifest):
    return (
        ("合成案例" if manifest["data_kind"] == "fixture" else "工程装配")
        + " · "
        + manifest["version"]
        + " · "
        + manifest["timestamp"]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for prefix in ("", "old-"):
        for key in ("bom", "cpl", "ibom", "netlist", "release"):
            parser.add_argument("--" + prefix + key, type=Path)
    parser.add_argument("--xy", type=float, default=0.05)
    parser.add_argument("--angle", type=float, default=1.0)
    parser.add_argument("--out", type=Path, help="仓库内新目录，输出核对表与离线装配图")
    args = parser.parse_args()

    def get(prefix):
        b, c, i, n = [getattr(args, prefix + k) for k in ("bom", "cpl", "ibom", "netlist")]
        release = getattr(args, prefix + "release")
        if prefix and not any((b, c, i, n, release)):
            return None
        if release and not any((b, c, i, n)):
            return read_release(release)
        if release:
            parser.error("发布目录模式不得混入外部文件")
        if i and not b and not c:
            s = read_ibom(i.read_bytes())
        elif not i and b and c:
            s = read_pair(b.read_bytes(), c.read_bytes())
        else:
            parser.error("请提供 BOM 与 CPL 一对文件，或一个 iBOM JSON")
        return with_nets(s, n.read_bytes()) if n else s

    now = get("")
    report = review(now, get("old_"), args.xy, args.angle)
    body = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.out:
        from tempfile import TemporaryDirectory

        from assembly_view import render

        dest = args.out.resolve()
        if (
            dest.exists()
            or not dest.is_relative_to(ROOT)
            or dest.relative_to(ROOT).parts[0] not in ("exports", ".local", "tests")
        ):
            raise ValueError("请使用仓库 exports、tests 或 .local 下的新目录")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=dest.parent) as td:
            stage = Path(td) / "report"
            stage.mkdir()
            (stage / "Assembly.json").write_text(body + "\n", encoding="utf8", newline="\n")
            title = "独立核对"
            if "identity" in now:
                title += " · " + now["identity"]["version"]
                if report.get("old_release"):
                    title += " 对比 " + report["old_release"]["version"]
            (stage / "Assembly.html").write_bytes(render(now, report, title))
            stage.rename(dest)
    print(body)
    return int(bool(report["changes"] or report["pending"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        OverflowError,
        OSError,
        csv.Error,
    ) as exc:
        print(f"装配核对失败 · {exc}", file=sys.stderr)
        sys.exit(2)
