"""独立数据工具。只读 JSON，结果送往标准输出。"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from bench_factory import FACTORY
from bench_lab import lab
from bench_signal import SIGNAL
from bench_single import SINGLE
from bench_spatial import SPATIAL
from bench_supply import supply
from bench_trace import trace
from controller import MODULES, PACKS, loads
from engineering import canonical, fields, ident, require, unique

LEGACY = {
    "lab": (("T07", "T08", "T09"), lab),
    "trace": (("T04", "T05", "T06"), trace),
    "supply": (("T01", "T02", "T03"), supply),
}
LEGACY_NAMES = {
    "T01": "多板用料合并",
    "T02": "库存齐套",
    "T03": "整包补料",
    "T04": "引脚与网络反查",
    "T05": "最少跨接路径",
    "T06": "测点覆盖",
    "T07": "批次读数统计",
    "T08": "相邻轮次漂移",
    "T09": "复测队列",
}
LIMIT = 1024 * 1024
FAMILIES = {**SIGNAL, **SPATIAL, **FACTORY}
ORIGINAL = {
    "G01": ("备料", "supply"),
    "G02": ("查线", "trace"),
    "G03": ("台架复测", "lab"),
}
GROUPS = {k: v[0] for k, v in {**ORIGINAL, **FAMILIES}.items()}
STANDALONE = {k: LEGACY_NAMES[k] for k in ("T01", "T04", "T07")} | {
    k: v[0] for k, v in SINGLE.items()
}
CHILDREN = {k: list(LEGACY[src][0]) for k, (_, src) in ORIGINAL.items()} | {
    k: [k + "." + op for op in ops.split()] for k, (_, _, ops) in FAMILIES.items()
}
NAMES = {**LEGACY_NAMES, **STANDALONE, **GROUPS}
for parent in FAMILIES:
    for sub in CHILDREN[parent]:
        NAMES[sub] = GROUPS[parent] + " · " + sub.split(".")[1]
SOURCES = {**{k: k for k in LEGACY}, **{k: k for k in FAMILIES | SINGLE}}


PARAMS = {
    "G04": "values_ohm:array target_ohm:number tolerance_pct:number",
    "G05": "r_ohm:number c_nf:number frequencies_hz:array",
    "G06": "channels:integer rate_hz:integer bytes_per_sample:integer seconds:integer buffer_bytes:integer link_bytes_s:integer",
    "G07": "bits:integer vref_v:number codes:array inputs_v:array",
    "G08": "samples:array predict:array",
    "G09": "samples:array threshold:number",
    "G10": "points_mm:object board_mm:array rotation_deg:integer mirror_x:boolean offset_mm:array",
    "G11": "sheet_mm:array unit_mm:array gap_mm:number margin_mm:number",
    "G12": "board_mm:array centers_mm:object diameters_mm:object clearance_mm:number",
    "G13": "expected:array observed:array",
    "G14": "devices:object candidates:array",
    "G15": "stock_mm:integer kerf_mm:integer lengths_mm:array",
    "G16": "before:object after:object",
    "G17": "jobs_s:object stations:integer budget_s:integer",
    "G18": "serials:array events:array",
    "T10": "marks:array",
    "T11": "codes:array",
    "T12": "ranges:array",
    "T13": "unit:string values:array",
    "T14": "bits:integer value:integer fields:object",
    "T15": "hex_bytes:string",
    "T16": "db:array",
}


OPTIONAL = {
    "T10": "tolerance_pct:number",
    "T11": "tolerance_pct:number",
    "T12": "exclude:array",
    "T13": "grid_mm:number",
    "T14": "signed:array",
    "T15": "offset:integer length:integer",
    "T16": "input_v:number",
    "G14": "excluded:array",
    "G15": "remnants_mm:array",
    "G16": "no_reuse:array",
    "G17": "setup_s:integer",
    "G18": "target_pct:integer",
    "G09": "fall_threshold:number",
    "G10": "bodies_mm:object",
    "G11": "mixed:boolean",
    "G12": "edge_mm:number",
    "G13": "pin_labels:array",
    "supply": "spares_per_kit:object",
    "trace": "blocked:array",
    "lab": "robust:boolean drift_basis:string",
    "G04": "max_error_pct:number",
    "G05": "tolerances_pct:array",
    "G06": "overhead_bytes:integer pause_ms:integer",
    "G07": "lower_v:number",
    "G08": "max_residual:number",
}


def input_schema():
    props = {k: {"type": "object"} for k in LEGACY}
    for k, spec in PARAMS.items():
        properties = {}
        for item in spec.split():
            field, kind = item.split(":")
            properties[field] = {"type": kind}
        props[k] = {
            "type": "object",
            "description": NAMES[k],
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        }
    for k, spec in OPTIONAL.items():
        choices = props[k].setdefault("properties", {})
        for item in spec.split():
            field, kind = item.split(":")
            choices[field] = {"type": kind}
    return props


def catalog():
    sections = {
        "主控": ["M00"],
        "流程模块": list(MODULES),
        "专项包": list(PACKS),
        "工具组": list(GROUPS),
        "独立工具": list(STANDALONE),
        "共享入口": ["src/workbench.py", "src/eda_mcp.py", "src/bench_report.py"],
    }
    return {
        "parts": sections,
        "total": sum(map(len, sections.values())),
        "groups": {
            k: {
                "name": title,
                "source": ORIGINAL[k][1] if k in ORIGINAL else k,
                "actions": CHILDREN[k],
            }
            for k, title in GROUPS.items()
        },
        "standalone": STANDALONE,
        "parameters": PARAMS,
        "optional": OPTIONAL,
    }


def evaluate(data, tools):
    output = {}
    for key, (codes, fn) in LEGACY.items():
        parent = next(k for k, (_, source) in ORIGINAL.items() if source == key)
        selected = tools.intersection(codes)
        if parent in tools or selected:
            require(key in data, "缺少 " + key + " 数据")
            require(
                not (parent in tools and selected),
                "请勿同时提交工具组与组内工具 " + parent,
            )
            try:
                results = fn(data[key], set(codes) if parent in tools else selected)
            except ValueError as exc:
                raise ValueError(key + " / " + str(exc)) from exc
            if parent in tools:
                output[parent] = results
            else:
                output.update(results)
    for k, (_, fn, ops) in (FAMILIES | SINGLE).items():
        selected = tools.intersection(CHILDREN.get(k, []))
        if k not in tools and not selected:
            continue
        require(not (k in tools and selected), "请勿重复选择整组与子项 " + k)
        require(k in data, "缺少 data." + k)
        try:
            tables = fn(data[k])
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(k + " / " + str(exc)) from exc
        require(list(tables) == ops.split(), k + " 输出与目录不一致")
        if selected:
            for code in selected:
                op = code.split(".")[1]
                output[code] = {op: tables[op]}
        else:
            output[k] = tables
    return output


def run(job):
    fields(job, "revision tools data")
    revision = ident(job["revision"])
    tools = unique(job["tools"], len(NAMES))
    data = job["data"]
    payload = canonical(job)
    require(len(payload) <= LIMIT, "输入超过 1 MiB")
    require(set(tools) <= NAMES.keys(), "未知工具编号")
    fields(data, "", " ".join(SOURCES))
    output = evaluate(data, set(tools))
    return {
        "revision": revision,
        "input_sha256": hashlib.sha256(payload).hexdigest(),
        "results": {key: output[key] for key in tools},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", type=Path, help="省略时从标准输入读入")
    parser.add_argument("--only", nargs="+", help="仅运行指定编号，例如 T01 T02")
    parser.add_argument(
        "--html", action="store_true", help="向标准输出写入可筛选的离线报告"
    )
    parser.add_argument("--list", action="store_true", help="列出所有可调用编号")
    parser.add_argument(
        "--catalog", action="store_true", help="查看组成清单和工具组子项"
    )
    parser.add_argument(
        "--attention", action="store_true", help="仅输出需复核的结果行及理由（JSON）"
    )
    args = parser.parse_args()
    if args.html and args.attention:
        parser.error("--attention 输出 JSON，网页请直接使用待复核筛选")
    if args.catalog:
        print(json.dumps(catalog(), ensure_ascii=False, indent=2))
        return 0
    if args.list:
        print(json.dumps(NAMES, ensure_ascii=False, indent=2))
        return 0
    try:
        if args.input:
            with args.input.open("rb") as f:
                raw = f.read(LIMIT + 1)
        else:
            raw = sys.stdin.buffer.read(LIMIT + 1)
        require(len(raw) <= LIMIT, "文件超过 1 MiB")
        job = loads(raw.decode("utf-8-sig"))
        if args.only:
            fields(job, "revision tools data")
            job["tools"] = args.only
        result = run(job)
        if args.attention:
            from bench_report import attention

            result = attention(result)
        if args.html:
            from bench_report import render

            sys.stdout.buffer.write(render(result, NAMES).encode("utf8"))
        else:
            print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    except (ValueError, OSError, RecursionError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
