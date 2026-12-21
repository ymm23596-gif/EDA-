"""独立数据工具。只读 JSON，结果送往标准输出。"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from bench_lab import lab
from bench_supply import supply
from bench_trace import trace
from controller import loads
from engineering import canonical, fields, ident, require, unique

GROUPS = {
    "lab": (("T07", "T08", "T09"), lab),
    "trace": (("T04", "T05", "T06"), trace),
    "supply": (("T01", "T02", "T03"), supply),
}
NAMES = {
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


def run(job):
    fields(job, "revision tools data")
    revision = ident(job["revision"])
    tools = unique(job["tools"], 9)
    data = job["data"]
    require(len(canonical(job)) <= LIMIT, "输入超过 1 MiB")
    known = {k for codes, _ in GROUPS.values() for k in codes}
    require(set(tools) <= known, "未知工具编号")
    fields(data, "", " ".join(GROUPS))
    output = {}
    for group, (codes, fn) in GROUPS.items():
        selected = set(tools).intersection(codes)
        if selected:
            require(group in data, "缺少 " + group + " 数据")
            try:
                output.update(fn(data[group], selected))
            except ValueError as exc:
                raise ValueError(group + " / " + str(exc)) from exc
    return {
        "revision": revision,
        "input_sha256": hashlib.sha256(canonical(job)).hexdigest(),
        "results": {key: output[key] for key in tools},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", type=Path, help="省略时从标准输入读入")
    parser.add_argument("--only", nargs="+", help="仅运行指定编号，例如 T01 T02")
    parser.add_argument(
        "--html", action="store_true", help="向标准输出写入可筛选的离线报告"
    )
    parser.add_argument("--list", action="store_true", help="列出独立工具")
    args = parser.parse_args()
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
