"""按实放铜形复核同网几何连通、层间跨度和差分线段总长。仅使用离线回执。"""

import argparse
import json
import sys
from pathlib import Path

from controller import loads
from footprint_geometry import construct
from land_review_cli import _snapshot, materialize
from native_checks import name, number, require
from sheet_atlas_cli import _path, _shape
from trace_passage import analyze


def pair_rows(records, groups, limit):
    require(
        isinstance(groups, list) and number(limit, "线段差值筛选线") > 0,
        "分组或筛选线错误",
    )
    table = {r["net"]: r for r in records}
    names = set()
    used = set()
    results = []
    for row in groups:
        require(isinstance(row, list) and len(row) == 3, "每组需提供名称和两个网名")
        group, a, b = [name(value, "分组") for value in row]
        require(
            group not in names
            and a != b
            and {a, b} <= table.keys()
            and not used.intersection([a, b]),
            "重复分组、重复网络或网络缺失",
        )
        used.update((a, b))
        names.add(group)
        x, y = table[a], table[b]
        delta = span = over = None
        if x["via_span_sum_mil"] is not None and y["via_span_sum_mil"] is not None:
            delta = round(abs(x["length_mil"] - y["length_mil"]), 8)
            span = round(abs(x["via_span_sum_mil"] - y["via_span_sum_mil"]), 6)
            over = delta > limit
        results.append(
            {
                "group": group,
                "nets": [a, b],
                "line_sum_delta_mil": delta,
                "via_span_delta_mil": span,
                "above_screen": over,
                "line_sum_only": x["line_sum_only"] or y["line_sum_only"],
            }
        )
    return results


def summarize(result):
    series = result["records"]
    vs = [p for r in series for p in r["nominal"]["barrels"] if p["key"][0] == "VIA"]
    return {
        "version": result["version"],
        "targets": len(series),
        "nominal_pad_paths": sum(r["nominal"]["pad_path"] for r in series),
        "shrunken_pad_paths": sum(r["shrunken"]["pad_path"] for r in series),
        "unstable": sum(not r["stable"] for r in series),
        "disjoint_copper": sum(r["nominal"]["components"] != 1 for r in series),
        "line_sum_only": sum(r["line_sum_only"] for r in series),
        "api_mismatches": sum(r["length_gap_mil"] > 0.01 for r in series),
        "vias": len(vs),
        "via_touch_other_than_two_layers": sum(len(p["layers"]) != 2 for p in vs),
        "groups": len(result["pairs"]),
        "with_delta": sum(p["above_screen"] is not None for p in result["pairs"]),
        "above_screen": sum(p["above_screen"] is True for p in result["pairs"]),
        "release": False,
    }


def generate(manifest, output=None):
    src = Path(manifest).resolve(strict=True)
    folder = src.parent
    require(
        src.suffix.lower() == ".json" and 0 < src.stat().st_size <= 2 * 1024 * 1024,
        "复核清单大小或扩展名错误",
    )
    cfg = loads(src.read_text("utf-8-sig"))
    inputs = ("land", "stack", "lengths")
    _shape(
        cfg,
        ("schema", "version", "pcb", "unit", "targets", "pairs", "screen_mil", *inputs),
        ("reference", "poured_scale", "lines", "reference_layers"),
    )
    require(
        cfg["schema"] == "trace-review/1" and cfg["unit"] == "mil", "清单版本或单位无效"
    )
    dst = _path(folder, output, ".json") if output is not None else None
    if dst:
        require(
            not dst.exists() and not dst.is_symlink() and dst.parent.is_dir(),
            "输出目录须存在，且禁止覆盖",
        )
    bound = _snapshot(folder, "land", cfg["land"])
    require(
        all(bound[k] == cfg[k] for k in ("version", "pcb", "unit")),
        "工程版次、板号或单位不同",
    )
    parts, lib, text = materialize(
        _path(folder, cfg["land"]["file"], ".json").parent.resolve(), bound
    )
    stack = _snapshot(folder, "stack", cfg["stack"])
    lengths = _snapshot(folder, "lengths", cfg["lengths"])
    direct = None
    if "lines" in cfg:
        direct = _snapshot(folder, "lines", cfg["lines"])
        inputs = (*inputs, "lines")
    scale = cfg.get("poured_scale")
    if scale is not None:
        require(number(scale, "覆铜换算系数") > 0, "无效覆铜比例")
    layout = construct(parts, lib, step=0.5)
    result = analyze(
        layout,
        text,
        stack,
        lengths,
        cfg["targets"],
        poured_scale=scale,
        reference=cfg.get("reference"),
        line_snapshot=direct,
    )
    result.update(
        version=cfg["version"],
        poured_scale=scale,
        screen_mil=cfg["screen_mil"],
        pairs=pair_rows(result["records"], cfg["pairs"], cfg["screen_mil"]),
        sources={k: cfg[k]["sha256"] for k in inputs},
        board_sources={k: v["sha256"] for k, v in bound["source"].items()},
    )
    result["summary"] = summarize(result)
    if "reference_layers" in cfg:
        from reference_paths import measure

        scan = measure(layout, text, result, cfg["reference_layers"])
        result["projection"] = scan
        result["summary"]["projection"] = {
            k: scan[k]
            for k in ("line_nets", "outside", "without_anchor", "nets_without_anchor")
        }
    if dst:
        data = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2).encode(
            "utf8"
        )
        with dst.open("xb") as dest:
            dest.write(data)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("manifest")
    parser.add_argument("--out", help="清单目录下的新 JSON 文件。省略则只打印统计。")
    args = parser.parse_args()
    try:
        result = generate(args.manifest, args.out)
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        OSError,
        ArithmeticError,
        ImportError,
    ) as exc:
        print("复核未完成 · " + str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
