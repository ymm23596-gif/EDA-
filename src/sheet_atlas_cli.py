"""从已落盘的专业版 SVG、器件和引脚快照生成只读离线看图页。"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PureWindowsPath

from native_checks import name, require
from sheet_atlas import build_atlas
from symbol_strokes import LIMIT


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "JSON 字段重复")
        obj[key] = value
    return obj


def _shape(obj, required, optional=()):
    require(
        isinstance(obj, dict)
        and set(required) <= obj.keys() <= set(required) | set(optional),
        "缺少字段或含未定义字段",
    )


def _path(folder, value, extension):
    raw = name(value, "文件名")
    path = PureWindowsPath(raw)
    require(
        not path.drive
        and not path.root
        and not re.search(r'[:\\*?"<>|\x00-\x1f]', raw)
        and all(
            part not in {"", ".", ".."}
            and part.rstrip(" .") == part
            and not PureWindowsPath(part).is_reserved()
            for part in raw.split("/")
        )
        and path.suffix.lower() == extension,
        "请用相对文件名，子目录以 / 分隔",
    )
    result = folder.joinpath(*path.parts)
    require(result.resolve().is_relative_to(folder), "路径越出清单目录")
    return result


def _load_layer(folder, layer):
    _shape(layer, ("svg", "sha256", "items"))
    p = _path(folder, layer["svg"], ".svg")
    require(p.is_file() and 0 < p.stat().st_size <= LIMIT, "预览不存在或单页大小超限")
    blob = p.read_bytes()
    digest = hashlib.sha256(blob).hexdigest()
    require(layer["sha256"] == digest, "预览与清单指纹不同")
    items = layer["items"]
    require(isinstance(items, list), "器件列表无效")
    for item in items:
        _shape(item, ("uid", "ref", "anchor", "pins"))
        anchor, pins = item["anchor"], item["pins"]
        require(
            isinstance(anchor, list) and len(anchor) == 2 and isinstance(pins, list),
            "缺少锚点或引脚清单",
        )
        for pin in pins:
            require(
                isinstance(pin, list) and len(pin) == 7 and type(pin[2]) is bool,
                "引脚必须按七列提供，NC 为布尔值",
            )
    return {"svg": blob, "items": items}


def generate(manifest, output=None):
    """未给输出名时完整验证但不落盘。所有相对路径均以清单所在目录为准。"""
    manifest = Path(manifest).resolve(strict=True)
    folder = manifest.parent
    require(
        manifest.is_file()
        and manifest.suffix.lower() == ".json"
        and manifest.stat().st_size <= LIMIT,
        "请提供有效的 JSON 快照清单",
    )
    dst = _path(folder, output, ".html") if output is not None else None
    if dst:
        require(
            not dst.exists() and not dst.is_symlink() and dst.parent.is_dir(),
            "输出已存在或上级目录缺失",
        )
    obj = json.loads(manifest.read_text("utf-8-sig"), object_pairs_hook=_unique)
    _shape(
        obj,
        ("schema", "title", "version", "pages", "expected"),
        ("reference", "credit"),
    )
    require(
        obj["schema"] == "sheet-atlas/1" and isinstance(obj["pages"], list),
        "清单版本或图页格式错误",
    )
    expected = obj["expected"]
    _shape(expected, ("pages", "refs", "units", "pins", "pairs"))
    require(
        all(type(v) is int and v >= 0 for v in expected.values()),
        "预期数量必须为非负整数",
    )
    reference, credit = obj.get("reference", ""), obj.get("credit", "")
    require(
        isinstance(credit, str) and isinstance(reference, str), "来源或对照版本错误"
    )
    pages = []
    refs = set()
    units = pins = pairs = 0
    for index, row in enumerate(obj["pages"], 1):
        try:
            _shape(row, ("name", "current"), ("prior", "pairs"))
            current = _load_layer(folder, row["current"])
            page = {"name": row["name"], "current": current}
            if "prior" in row:
                page["prior"] = _load_layer(folder, row["prior"])
            comparisons = row.get("pairs", [])
            require(
                isinstance(comparisons, list)
                and all(
                    isinstance(v, list)
                    and len(v) == 2
                    and all(isinstance(k, str) for k in v)
                    for v in comparisons
                ),
                "对照项必须是两图元的 ID",
            )
            page["pairs"] = comparisons
            pairs += len(comparisons)
            for item in current["items"]:
                refs.add(name(item["ref"], "位号"))
                units += 1
                pins += len(item["pins"])
            pages.append(page)
        except (ValueError, OSError) as err:
            raise ValueError(f"第 {index} 页 · {err}") from err
    counts = {
        "pages": len(pages),
        "refs": len(refs),
        "units": units,
        "pins": pins,
        "pairs": pairs,
    }
    require(counts == expected, "复核数量不符，实际为 " + str(counts))
    html = build_atlas(pages, obj["title"], obj["version"], reference, credit)
    content = html.encode("utf8")
    if dst:
        with dst.open("xb") as file:
            file.write(content)
    return dict(
        counts,
        sha256=hashlib.sha256(content).hexdigest(),
        written=bool(dst),
        release=False,
    )


def main():
    parser = argparse.ArgumentParser(
        description="用本地快照生成离线原理图，默认只核对。"
    )
    parser.add_argument("manifest", help="sheet-atlas/1 格式的 JSON 文件")
    parser.add_argument("--output", help="相对清单目录的新 HTML 文件名")
    args = parser.parse_args()
    try:
        summary = generate(args.manifest, args.output)
    except (ValueError, OSError, OverflowError, RecursionError, RuntimeError) as err:
        print("看图页生成失败 · " + str(err), file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
