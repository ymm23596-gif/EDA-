"""统一公开题的可复测对照。不读取工程，不使用自动回退，不自动申报厂商。"""

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor

from controller import engine_digest
from model_api import PROVIDERS, ModelError, endpoint, identifier, readiness, send
from model_bench import challenge, grade, vendor_hint
from model_tools import ROOT, VERSION, obj

SCHEMA = "eda-comparison/1"


def stamp():
    return {
        "schema": SCHEMA,
        "version": VERSION,
        "engine": engine_digest(ROOT),
        "sample_sha256": hashlib.sha256(challenge().encode()).hexdigest(),
    }


def targets(items, base):
    if not 1 <= len(items) <= 16 or len(set(items)) != len(items):
        raise ValueError("请指定 1 至 16 个不重复的平台与模型组合")
    if base and not any(p == "custom" for p, m in items):
        raise ValueError("--base 只用于 custom")
    rows = []
    for provider, model in items:
        if provider not in PROVIDERS:
            raise ValueError("未知平台，请使用 list 查看")
        target = base if provider == "custom" else None
        url = endpoint(provider, model, target)
        ready = readiness(provider, target)
        rows.append({"provider": provider, "model": model, "url": url, **ready})
    return rows


def attempt(row, base, timeout):
    provider = row["provider"]
    model = row["model"]
    result = {
        "provider": provider,
        "model": model,
        "reported": None,
        "ms": 0,
        "status": "skipped",
        "code": row["code"],
        "grade": None,
    }
    if not row["ready"]:
        return result
    start = time.monotonic()
    try:
        text, result["reported"] = send(
            provider,
            model,
            challenge(),
            base if provider == "custom" else None,
            timeout=timeout,
        )
        result["grade"] = grade(text)
        result.update(
            status="pass" if result["grade"]["passed"] else "wrong", code=None
        )
    except ModelError as exc:
        result.update(status="failed", code=exc.code)
    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
    ):
        result.update(status="failed", code="answer_format")
    finally:
        result["ms"] = round((time.monotonic() - start) * 1000)
    return result


def summary(rows):
    counts = {
        key: sum(r["status"] == key for r in rows)
        for key in ("pass", "wrong", "failed", "skipped")
    }
    return {
        **counts,
        "requests": len(rows) - counts["skipped"],
        "pending_vendor_review": sorted(
            {
                v
                for r in rows
                if r["status"] == "pass"
                and r["reported"]
                and (v := vendor_hint(r["provider"]))
            }
        ),
        "unconfirmed_identity": sum(
            r["status"] == "pass"
            and (not r["reported"] or not vendor_hint(r["provider"]))
            for r in rows
        ),
    }


def compare(items, base, execute, jobs, timeout):
    rows = targets(items, base)
    if not execute:
        return {
            "status": "仅预览，实际发送请加 --send",
            "jobs": jobs,
            "timeout": timeout,
            "max_requests": sum(r["ready"] for r in rows),
            "targets": rows,
            "prompt": challenge(),
        }
    from datetime import UTC, datetime

    info = stamp()
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(lambda row: attempt(row, base, timeout), rows))
    if info != stamp():
        raise ValueError("运行期间软件版本或样例有变动，结果不可比较")
    return {
        **info,
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "results": results,
        "summary": summary(results),
    }


def verify(data):
    """重算答案与汇总，不用用户提交的通过标志作判据。"""
    info = stamp()
    obj(data, (*info, "utc", "results", "summary"))
    if any(data[k] != v for k, v in info.items()):
        raise ValueError("软件版本、程序或题目不同，请使用同一基线")
    rows = data["results"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 16:
        raise ValueError("报告缺少有效记录")
    seen = set()
    for row in rows:
        obj(row, ("provider", "model", "reported", "ms", "status", "code", "grade"))
        pair = (row["provider"], identifier(row["model"]))
        if (
            pair in seen
            or pair[0] not in PROVIDERS
            or type(row["ms"]) is not int
            or row["ms"] < 0
        ):
            raise ValueError("平台记录重复或参数有误")
        seen.add(pair)
        if row["reported"] is not None:
            identifier(row["reported"])
        if row["status"] in ("pass", "wrong"):
            actual = grade(json.dumps(row["grade"]["answer"]))
            if (
                row["code"] is not None
                or (row["status"] == "pass") != actual["passed"]
                or canonical(actual) != canonical(row["grade"])
            ):
                raise ValueError("逐项检查与答案不符")
        elif (
            row["status"] not in ("failed", "skipped")
            or row["grade"] is not None
            or not isinstance(row["code"], str)
            or not row["code"]
        ):
            raise ValueError("异常记录格式不正确")
    result = summary(rows)
    if canonical(result) != canonical(data["summary"]):
        raise ValueError("汇总不符")
    return {
        "consistent": True,
        "summary": result,
        "scope": "只核对基线、可复算答案和统计，无法证明请求发生或提供商身份",
    }


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)
