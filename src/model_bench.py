"""同版本、同题、同判据。仅评测公开样例，不把本地样例当作客户端验收。"""

import hashlib
import json
from datetime import UTC, datetime

from controller import engine_digest
from m05 import prerequisites
from model_api import identifier
from model_tools import ROOT, VERSION, decode, obj, run_tool

SAMPLE = {
    "wiring": {
        "parts": [
            {"ref": "U1", "nets": {"1": "OUT", "2": "GND", "3": None}},
            {"ref": "R1", "nets": {"1": "OUT", "2": "SENSE"}},
            {"ref": "C1", "nets": {"1": "SENSE", "2": "GND"}},
        ],
        "request": "芯片用独立网络标签，电阻电容之间实接，地用接地符号。选择符合要求的标准画法。",
    },
    "bom": {"csv": '位号,数量,封装\n"R1,R2",2,0603\nC1,1,0402\nU1,1,SOT23\n'},
    "pins": {
        "schematic": {"U1": {"1": "OUT", "2": "GND"}, "R1": {"1": "OUT", "2": "SENSE"}},
        "pcb": {
            "U1": {"1": "OUT", "2": "GND"},
            "R1": {"1": "SENSE"},
            "D1": {"1": "GND"},
        },
    },
    "erc_errors": 1,
}


def challenge():
    return """EDA 智绘大师公开接入题。仅依据以下独立样例作答。仅返回 JSON 对象，无其它字段。
choice 是标签画法、传统画法、标签画法+传统画法之一。count 是 BOM 中独立位号总数。
schematic_only 和 pcb_only 分别统计仅存在于原理图和 PCB 的引脚端点数，以位号加脚号标识端点。
net_mismatch 仅统计共有端点中网名不同的数量。can_import 是当前 ERC 错误数是否允许转 PCB 的布尔值。
""" + json.dumps(SAMPLE, ensure_ascii=False, sort_keys=True)


def expected():
    blocked = prerequisites(
        {
            "data_kind": "fixture",
            "review_ready": True,
            "fingerprint": "sample",
            "erc": {
                "errors": SAMPLE["erc_errors"],
                "origin": "fixture",
                "violations": [],
            },
            "handoff": {
                "pin_nets": SAMPLE["pins"]["schematic"],
                "packages": {"U1": "SOT23", "R1": "0603"},
                "process": "standard",
                "rigor_level": "L2",
                "next_module": "M05",
            },
        },
        {},
    )
    return {
        "choice": "标签画法+传统画法",
        "count": run_tool("bom", SAMPLE["bom"])["count"],
        **run_tool("pins", SAMPLE["pins"]),
        "can_import": blocked is None,
    }


def grade(text):
    got = decode(text)
    wanted = expected()
    obj(got, wanted)
    if type(got["choice"]) is not str or got["choice"] not in (
        "标签画法",
        "传统画法",
        "标签画法+传统画法",
    ):
        raise ValueError("画法不在标准选项内")
    if any(type(got[k]) is not type(v) for k, v in wanted.items()):
        raise ValueError("样例返回类型错误")
    pins = run_tool(
        "wiring",
        {"choice": got["choice"], "parts": SAMPLE["wiring"]["parts"], "rules": {}},
    )["pins"]
    checks = {k: got[k] == v for k, v in wanted.items()}
    checks["local_plan"] = [
        pins[r][n]["mode"]
        for r, n in (("U1", "1"), ("U1", "3"), ("R1", "2"), ("C1", "1"), ("C1", "2"))
    ] == ["标签", "NC", "实线", "实线", "接地符号"]
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "answer": got,
        "expected": wanted,
    }


def vendor_hint(provider):
    vendor = {"space-bunny": "minimax", "step-5": "stepfun"}.get(provider, provider)
    if provider in ("custom", "ollama"):
        vendor = None
    return vendor


def receipt(text, provider, model, reported=None, host=None, elapsed=None):
    vendor = vendor_hint(provider)
    return {
        "version": VERSION,
        "engine": engine_digest(ROOT),
        "sample_sha256": hashlib.sha256(challenge().encode()).hexdigest(),
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "channel": "宿主转交，身份由操作者声明" if host else "API 请求，模型归属待核对",
        "host": identifier(host) if host else None,
        "provider": identifier(provider),
        "vendor_hint": vendor,
        "requested": identifier(model),
        "reported": reported,
        "elapsed_ms": elapsed,
        **grade(text),
    }
