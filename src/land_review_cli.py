"""离线复核同版封装、实放焊盘、过孔和助焊图形。仅接受本机 CLI 回执。"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from controller import loads
from footprint_geometry import construct
from native_checks import name, require
from placed_copper import bind
from sheet_atlas_cli import _path, _shape
from via_stencil import examine

SOURCES = {
    "document": ".txt",
    "components": ".json",
    "placed": ".json",
    "masks": ".json",
    "vias": ".json",
    "libraries": ".json",
}


def _snapshot(base, kind, descriptor):
    _shape(descriptor, ("file", "sha256"))
    path = _path(base, descriptor["file"], SOURCES.get(kind, ".json"))
    require(
        path.is_file() and 0 < path.stat().st_size <= 256 * 1024 * 1024,
        f"{kind} 缺失或过大",
    )
    data = path.read_bytes()
    require(
        hashlib.sha256(data).hexdigest() == descriptor["sha256"], f"{kind} 摘要不符"
    )
    raw = data.decode("utf-8-sig")
    return raw if kind == "document" else loads(raw)


def prepare(manifest):
    src = Path(manifest).resolve(strict=True)
    require(
        src.suffix.lower() == ".json" and 0 < src.stat().st_size <= 65536,
        "请输入小型 JSON 清单",
    )
    config = loads(src.read_text("utf-8-sig"))
    parts, lib, _ = materialize(src.parent, config)
    return config, parts, lib


def materialize(folder, config):
    """从一份已读取的清单绑定全部输入，返回同次读取的 PCB 文档供后续复核。"""
    _shape(config, ("schema", "pcb", "version", "unit", "source", "counts"))
    require(
        config["schema"] == "land-review/1" and config["unit"] == "mil",
        "清单版本或源单位不符",
    )
    name(config["version"], "版本")
    _shape(config["source"], SOURCES)
    _shape(config["counts"], ("components", "pads", "vias", "libraries"))
    require(
        all(type(n) is int and n >= 0 for n in config["counts"].values()),
        "数量不是非负整数",
    )
    payload = {k: _snapshot(folder, k, config["source"][k]) for k in SOURCES}
    data = payload["placed"]
    if isinstance(data, dict):
        _shape(data, ("rows",), ("extra",))
        data = data["rows"]
    lib = payload["libraries"]
    require(
        isinstance(lib, list)
        and all(
            isinstance(row, list) and len(row) == 2 and isinstance(row[0], str)
            for row in lib
        ),
        "封装库记录格式错误",
    )
    require(len(lib) == len(dict(lib)), "重复封装 ID")
    parts = bind(
        payload["document"],
        config["pcb"],
        data,
        payload["components"],
        payload["masks"],
        payload["vias"],
    )
    require(
        config["counts"]
        == {
            "components": len(parts.components),
            "pads": len(parts.pads),
            "vias": len(parts.vias),
            "libraries": len(lib),
        },
        "目标清单数量不符",
    )
    return parts, dict(lib), payload["document"]


def _key(results):
    return (
        sorted(
            (r["via"], r["pad"], r["category"], r.get("opening_intersection"))
            for r in results["records"]
        ),
        sorted(
            (r["id"], r["state"], sorted(r["apertures"]), r.get("overlap"))
            for r in results["stencil"]
        ),
        sorted(
            (r["component"], r["side"], r["opening"], r["contacts"])
            for r in results["multilayer_apertures"] + results["unassigned_or_shared"]
        ),
    )


def generate(manifest, output=None):
    folder = Path(manifest).resolve(strict=True).parent
    dst = _path(folder, output, ".json") if output is not None else None
    if dst:
        require(
            not dst.exists() and not dst.is_symlink() and dst.parent.is_dir(),
            "不覆盖现有文件，输出目录必须存在",
        )
    cfg, parts, lib = prepare(manifest)
    coarse = examine(construct(parts, lib, step=1))
    fine = examine(construct(parts, lib, step=0.5))
    require(_key(coarse) == _key(fine), "两档精度的接触分类不一致，需人工复核")

    def delta(section, key):
        return max(
            (
                abs(q.get(key, 0) - p.get(key, 0))
                for q, p in zip(coarse[section], fine[section], strict=True)
            ),
            default=0.0,
        )

    fine.update(
        version=cfg["version"],
        sources={k: x["sha256"] for k, x in cfg["source"].items()},
        comparison={
            "step_degrees": [1, 0.5],
            "same_classification": True,
            "max_distance_change_mil": delta("records", "distance_mil"),
            "max_opening_ratio_change": delta("stencil", "combined_fraction"),
        },
    )
    if dst:
        encoded = json.dumps(
            fine, allow_nan=False, ensure_ascii=False, indent=2
        ).encode("utf8")
        with dst.open("xb") as out:
            out.write(encoded)
    return fine


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("manifest")
    parser.add_argument(
        "--out", help="清单目录内未使用的 JSON 文件名。省略时只打印统计。"
    )
    args = parser.parse_args()
    try:
        result = generate(args.manifest, args.out)
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ArithmeticError,
        OSError,
        ImportError,
    ) as exc:
        print("未完成复核 · " + str(exc), file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "version",
                    "inputs",
                    "contact",
                    "categories",
                    "both_sides",
                    "stencil_counts",
                    "stencil_overlap",
                    "different_named_nets",
                    "comparison",
                    "release",
                )
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
