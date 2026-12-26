"""独立数据工具。只读 JSON，结果送往标准输出。"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from bench_electric import ELECTRIC
from bench_factory import FACTORY
from bench_lab import lab
from bench_planning import PLANNING
from bench_quick import QUICK
from bench_signal import SIGNAL
from bench_single import SINGLE as ORIGINAL_SINGLE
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
FAMILIES = {**SIGNAL, **SPATIAL, **FACTORY, **ELECTRIC, **PLANNING}
SINGLE = {**ORIGINAL_SINGLE, **QUICK}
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
    "G19": "voh_min_v:number vol_max_v:number source_ma:number sink_ma:number receivers:object",
    "G20": "segments:object current_a:number resistivity_ohm_mm2_m:number budget_mv:number",
    "G21": "step_a:number duration_us:number allowed_mv:number capacitors:object",
    "G22": "bits:integer pullup_ohm:number tolerance_pct:number error_codes:integer keys_ohm:object",
    "G23": "bitrate_bps:integer window_us:integer max_pct:number messages:object",
    "G24": "capacity_b:integer erase_b:integer partitions:object",
    "G25": "board_mm:array edge_mm:number gap_mm:number items:object",
    "G26": "requirements:object tests:object budget_s:integer",
    "T10": "marks:array",
    "T11": "codes:array",
    "T12": "ranges:array",
    "T13": "unit:string values:array",
    "T14": "bits:integer value:integer fields:object",
    "T15": "hex_bytes:string",
    "T16": "db:array",
    "T17": "targets_ohm:array stocked_ohm:array allowed_pct:number",
    "T18": "clock_a_ppm:number clock_b_ppm:number seconds:array budget_ms:number",
    "T19": "shunt_mohm:number tolerance_pct:number offset_uv:number readings_mv:array",
    "T20": "pairs_mm:object delay_ps_mm:number limit_ps:number",
}


OPTIONAL = {
    "T17": "stock_tolerance_pct:array",
    "T18": "initial_ms:number resync_s:number",
    "T19": "gain:number gain_error_pct:number",
    "T20": "extra_ps:object",
    "G23": "extra_windows_us:array blocking_us:integer",
    "G24": "planned_b:integer",
    "G25": "courtyard_mm:object keepouts:object",
    "G26": "mode:string mandatory:array",
    "G19": "ground_shift_mv:number reserve_mv:number",
    "G20": "fixed_mohm:number width_loss_pct:number thickness_loss_pct:number",
    "G21": "max_parallel:integer residual_mv:number",
    "G22": "guard_codes:integer contact_ohm:number",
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


NESTED = {
    "G19": (
        "receivers",
        "vih_min_v:number vil_max_v:number high_ua:number low_ua:number count:integer",
    ),
    "G20": ("segments", "length_mm:number width_mm:number thickness_um:number"),
    "G21": ("capacitors", "effective_uf:number esr_mohm:number count:integer"),
    "G23": (
        "messages",
        "payload_bytes:integer overhead_bits:integer period_us:integer retries:integer gap_us:integer",
    ),
    "G24": ("partitions", "offset_b:integer length_b:integer"),
    "G25": ("items", "center_mm:array body_mm:array side:string rotation_deg:integer"),
    "G26": ("tests", "seconds:integer covers:array"),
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
    for name, (field, spec) in NESTED.items():
        members = {
            k: {"type": t} for k, t in (item.split(":") for item in spec.split())
        }
        props[name]["properties"][field]["additionalProperties"] = {
            "type": "object",
            "properties": members,
            "required": list(members),
            "additionalProperties": False,
        }
    props["G22"]["properties"]["keys_ohm"]["additionalProperties"] = {
        "type": ["number", "null"]
    }
    props["G26"]["properties"]["requirements"]["additionalProperties"] = {
        "type": "integer",
        "minimum": 1,
        "maximum": 32,
    }
    props["T20"]["properties"]["pairs_mm"]["additionalProperties"] = {
        "type": "array",
        "items": {"type": "number"},
        "minItems": 2,
        "maxItems": 2,
    }
    props["G25"]["properties"]["keepouts"]["additionalProperties"] = props["G25"][
        "properties"
    ]["items"]["additionalProperties"]
    props["G25"]["properties"]["courtyard_mm"]["additionalProperties"] = {
        "type": "number",
        "minimum": 0,
    }
    props["G26"]["properties"]["mode"]["enum"] = ["greedy", "exact"]
    props["G26"]["properties"]["mandatory"].update(
        items={"type": "string"}, uniqueItems=True
    )
    props["T20"]["properties"]["extra_ps"]["additionalProperties"] = props["T20"][
        "properties"
    ]["pairs_mm"]["additionalProperties"]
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
        "nested": {k: {field: spec} for k, (field, spec) in NESTED.items()},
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


def request(job, baseline=None, view="full"):
    """命令行与模型共用入口。基线须是输入对象，禁止从模型参数读取路径。"""
    from bench_compare import compare, summary
    from bench_report import attention

    require(
        view in ("full", "summary", "attention", "changes"),
        "view 仅支持 full、summary、attention、changes",
    )
    require(view != "changes" or baseline is not None, "逐行对照需要 baseline")
    current = run(job)
    result = (
        current
        if view == "full"
        else summary(current)
        if view in ("summary", "changes")
        else attention(current)
    )
    previous = None
    if baseline is not None:
        try:
            previous = run(baseline)
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"对照输入无效 / {exc}") from exc
        result["comparison"] = compare(current, previous)
        if view == "changes":
            from bench_rows import changes

            result["row_changes"] = changes(current, previous)
    return result, previous


def model_request(args):
    fields(args, "revision tools data", "baseline view")
    if "baseline" in args:
        require(isinstance(args["baseline"], dict), "baseline 必须是输入对象")
    job = {k: args[k] for k in ("revision", "tools", "data")}
    return request(job, args.get("baseline"), args.get("view", "full"))[0]


def read_input(path):
    if path is None:
        raw = sys.stdin.buffer.read(LIMIT + 1)
    else:
        with path.open("rb") as f:
            raw = f.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "文件超过 1 MiB")
    return loads(raw.decode("utf-8-sig"))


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
    parser.add_argument(
        "--summary", action="store_true", help="结果摘要和各子项待复核行数"
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        help="原版本输入 JSON。和 --only 同用时两版选择相同编号",
    )
    parser.add_argument(
        "--changes",
        action="store_true",
        help="按行比较标识、变化字段和数值差，须提供 --baseline",
    )
    args = parser.parse_args()
    if (
        sum(
            [
                args.changes,
                args.summary,
                args.html,
                args.attention,
                args.catalog,
                args.list,
            ]
        )
        > 1
    ):
        parser.error("请仅选一个输出格式")
    if (args.catalog or args.list) and (args.baseline or args.only):
        parser.error("列出目录时无法执行对照或筛选")
    if args.catalog:
        print(json.dumps(catalog(), ensure_ascii=False, indent=2))
        return 0
    if args.list:
        print(json.dumps(NAMES, ensure_ascii=False, indent=2))
        return 0
    try:
        job = read_input(args.input)
        prior = read_input(args.baseline) if args.baseline else None
        if args.baseline:
            require(isinstance(prior, dict), "对照输入应为对象")
        if args.only:
            for obj in (job, prior):
                if obj is not None:
                    fields(obj, "revision tools data")
                    obj["tools"] = args.only
        result, previous = request(
            job,
            prior,
            "changes"
            if args.changes
            else "attention"
            if args.attention
            else "summary"
            if args.summary
            else "full",
        )
        if args.html:
            from bench_report import render

            sys.stdout.buffer.write(render(result, NAMES, previous).encode("utf8"))
        else:
            print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    except (ValueError, OSError, RecursionError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
