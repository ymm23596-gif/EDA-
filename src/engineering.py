"""只读复核入口。输入取自 JSON，所有判据均来自用户声明的工况。"""

import argparse
import hashlib
import importlib
import json
import math
import sys
from pathlib import Path

import controller

EXTENSIONS = controller.EXTENSIONS
LIMIT = 256 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(obj, names, optional=""):
    require(isinstance(obj, dict), "需要对象，字段为 " + names)
    required = set(names.split())
    missing = required - obj.keys()
    extra = obj.keys() - required - set(optional.split())
    require(not missing, "缺少字段 " + ", ".join(sorted(missing)))
    require(not extra, "未支持字段 " + ", ".join(sorted(map(str, extra))))
    return obj


def seq(items, limit=512):
    require(
        isinstance(items, list) and 0 < len(items) <= limit,
        f"需要 1 至 {limit} 项的数组",
    )
    return items


def ident(value):
    require(
        isinstance(value, str)
        and 0 < len(value) <= 160
        and value.strip() == value
        and value.isprintable(),
        "标识缺失或非法",
    )
    return value


def unique(items, limit=512):
    result = [ident(x) for x in seq(items, limit)]
    require(len(result) == len(set(result)), "标识重复")
    return result


def num(value, low=0, high=1e15):
    require(
        type(value) in (float, int) and low <= value <= high and math.isfinite(value),
        "数值越界或单位不符",
    )
    return value


def exact(number):
    """按 JSON 十进制数值进行边界比较，避免固定 epsilon 掩盖小越界。"""
    from fractions import Fraction

    return Fraction(str(number))


def pos(value):
    return num(value, 1e-15)


def integer(value, low, high):
    require(type(value) is int and low <= value <= high, "整数超出范围")
    return value


def pair(values, low=0):
    a, b = seq(values, 2)
    return num(a, low), num(b, low)


def interval(values, low=0):
    a, b = pair(values, low)
    require(a <= b, "区间下界不能大于上界")
    return a, b


def outcome(values, issues):
    return {"ok": not issues, "values": values, "issues": issues}


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()


def review(job):
    if not isinstance(job, dict) or "baseline" not in job:
        return _one(job)
    fields(job, "revision checks baseline","limits")
    require(len(canonical(job)) <= LIMIT, "本版与对照输入合计超过 256 KiB")
    baseline = job["baseline"]
    previous = _one(baseline)
    current = _one({k:v for k,v in job.items() if k!="baseline"})
    from engineering_diff import compare

    diff = compare(previous, current, baseline["checks"], job["checks"])
    from project_limits import relaxations
    diff["omissions"].extend(relaxations(baseline.get("limits",{}),job.get("limits",{})))
    current["comparison"] = diff
    current["ok"] = current["ok"] and not diff["omissions"]
    return current


def _one(job):
    fields(job, "revision checks","limits")
    revision = ident(job["revision"])
    checks = job["checks"]
    require(
        isinstance(checks, dict) and checks and checks.keys() <= EXTENSIONS.keys(),
        "未提供检查或编号未登记",
    )
    limits=job.get("limits",{})
    require(isinstance(limits,dict) and limits.keys()<=checks.keys() and ("limits" not in job or limits),"限值只能绑定本次已选检查且不可为空")
    data = canonical(job)
    require(len(data) <= LIMIT, "输入超过 256 KiB")
    results = {}
    # 先执行明细，最后从本次内存结果生成需求追溯。禁止读取外部给出的通过标记。
    for code in sorted(checks, key=lambda x: (x == "M26", x)):
        try:
            module = importlib.import_module(code.lower())
            if code == "M26":
                row = module.check(checks[code], results)
            else:
                row = module.check(checks[code])
                if hasattr(module, "link_issues"):
                    row["issues"].extend(
                        module.link_issues(checks, {**results, code: row})
                    )
                    row["ok"] = not row["issues"]
            if code in limits:
                from project_limits import apply
                apply(code,row,limits[code])
            canonical(row)
        except (ArithmeticError, KeyError, ValueError, TypeError, IndexError) as exc:
            raise ValueError(f"{code} 输入无效，{exc}") from exc
        results[code] = row
    return {
        "revision": revision,
        "input_sha256": hashlib.sha256(data).hexdigest(),
        "evidence": "仅复核所给数据和模型假设，不证明实物合格，不能替代 ERC、DRC 或交付授权。",
        "ok": all(x["ok"] for x in results.values()),
        "results": results,
    }


def closeout(job, state, manifest):
    """只登记重算结果，避免把原始序列号、坐标及电路参数抄入公开报告。"""
    report = review(job)
    require(report["revision"] == manifest["version"], "工程复核版本与交付不一致")
    checks = job["checks"]
    if "project_ids" in checks.get("M26", {}):
        ids = (state.get("schematic") or {}).get("req_coverage")
        require(
            isinstance(ids, (dict, list))
            and set(ids) == set(checks["M26"]["project_ids"]),
            "需求基线与 M04 不一致",
        )
    if "M24" in checks:
        import dft

        require("dft" in manifest.get("selections", []), "缺少 M11 测试点交付")
        expected = controller.loads(dft.files(state)["ProbeGuide.json"].decode())
        require(
            canonical(checks["M24"]["guide"]) == canonical(expected),
            "治具输入与 M11 交付不符",
        )
    if "M23" in checks and "S12" in manifest:
        require(
            checks["M23"]["variant"] == manifest["S12"]["variant"],
            "装配变体与 S12 不符",
        )
    if "M28" in checks and "S12" in manifest:
        require(
            checks["M28"]["variant"] == manifest["S12"]["variant"],
            "生产追溯变体与 S12 不符",
        )
    comparison = report.get("comparison")
    if comparison:
        require(not comparison["omissions"], "对照版本的检查或需求有遗漏，请核对范围")
    failed = [k for k, v in report["results"].items() if not v["ok"]]
    require(not failed, "工程复核未通过，请查看明细 " + ",".join(failed))
    summary = {k: report[k] for k in ("revision", "input_sha256", "evidence")}
    summary["checks"] = sorted(checks)
    if comparison:
        summary["baseline_sha256"] = comparison["input_sha256"]
    if "M26" in checks:
        summary["covered_pct"] = report["results"]["M26"]["values"]["covered_pct"]
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input", nargs="?", type=Path, help="复核 JSON 文件，省略时读取标准输入"
    )
    parser.add_argument(
        "--html", action="store_true", help="将离线 HTML 报告输出到标准输出"
    )
    parser.add_argument("--metrics",action="store_true",help="列出各项可设上下限的指标")
    args = parser.parse_args()
    if args.metrics:
        if args.input or args.html:
            parser.error("--metrics 需单独使用")
        from project_limits import METRICS
        print(json.dumps({k:v.split() for k,v in METRICS.items()},indent=2))
        return 0
    try:
        if args.input:
            with args.input.open("rb") as file:
                data = file.read(LIMIT + 1)
        else:
            data = sys.stdin.buffer.read(LIMIT + 1)
        require(len(data) <= LIMIT, "文件超过 256 KiB")
        report = review(controller.loads(data.decode("utf-8-sig")))
    except (OSError, ValueError, RecursionError) as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2
    if args.html:
        from engineering_report import render

        sys.stdout.buffer.write(render(report).encode("utf8"))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
