"""独立空会话联调。仅传递固定探针和测试词，不读取工程内容。"""

import json
import re
import subprocess

from m01 import query, sessions_by_id

# 下列数值为项目调用传入的参数个数。签名检查与实际业务测试分开。
CHECKS = {
    "DMT_Project": {"getCurrentProjectInfo": 0},
    "LIB_Device": {"batchSearchDevices": 1},
    "DMT_Schematic": {"getCurrentSchematicAllSchematicPagesInfo": 0},
    "SCH_Document": {"waitForAllDocsConsistent": 1},
    "SCH_Drc": {"check": 3},
    "DMT_Pcb": {"getCurrentPcbInfo": 0},
    "PCB_Layer": {"getStackup": 0},
    "PCB_Net": {"getNetlist": 0},
    "PCB_Drc": {"getCurrentRuleConfiguration": 0, "getNetRules": 0, "check": 3},
    "PCB_PrimitiveComponent": {"getAll": 0},
    "IPCB_PrimitiveComponent": {"getAllPins": 0},
    "PCB_PrimitiveLine": {"getAll": 0, "modify": 2},
    "PCB_PrimitiveArc": {"getAll": 0},
    "PCB_PrimitiveVia": {"getAll": 0},
    "PCB_PrimitivePour": {"getAll": 0, "rebuildAllCopperRegions": 0},
    "PCB_PrimitivePoured": {"getAll": 0},
    "PCB_PrimitiveString": {"getAll": 0, "modify": 2},
    "SYS_FileManager": {"getDocumentSource": 0, "setDocumentSource": 1},
    "DMT_EditorControl": {"getCurrentRenderedAreaImage": 0},
    "PCB_ManufactureData": {
        "getBomFile": 2,
        "getGerberFile": 3,
        "getPickAndPlaceFile": 3,
        "getPdfFile": 5,
    },
}
PROBE = """
const a=__CLI__.args;
if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid) throw Error("非空工程，停止");
return {echo:a.echo,empty:true};
"""


def signatures(client):
    rows = {}
    for cls, methods in CHECKS.items():
        for method, count in methods.items():
            try:
                doc = query(client, "doc", "api", "--class-name", cls, "--method-name", method)
                params = doc["params"]
                ok = bool(doc["returns"]["type"]) and sum(
                    p["required"] for p in params
                ) <= count <= len(params)
                if method == "check":
                    ok = ok and bool(
                        re.search(r"check\(true,\s*false,\s*true\)", doc.get("example", ""))
                    )
                rows[cls + "." + method] = "通过" if ok else "待复核"
            except (KeyError, ValueError, TypeError, subprocess.SubprocessError, OSError):
                rows[cls + "." + method] = "未取得签名"
    return rows


def temporary(client):
    def sessions():
        return sessions_by_id(query(client, "session", "list"))

    before = sessions()
    info = query(client, "open", "--headless", "true")
    key = str(info["sessionId"] if isinstance(info, dict) else info)

    def owned():
        row = sessions().get(key, {})
        return (
            key not in before
            and row.get("origin") == "cli"
            and row.get("status") == "alive"
            and row.get("headless") is True
            and not row.get("path")
        )

    if not owned():
        raise ValueError("未识别到独立 CLI 空会话，未操作其他窗口")
    try:
        echo = "EDA 智绘大师 · 只读联调"
        result = query(
            client,
            "invoke",
            "--session",
            key,
            "--timeout",
            "15000",
            "--code",
            PROBE,
            "--args",
            json.dumps({"echo": echo}, ensure_ascii=False),
        )
        if result != {"echo": echo, "empty": True}:
            raise ValueError("空会话回读失败")
        from m02 import library_search

        data = library_search(client, key, "100nF 0603", 0)
        candidates = data["candidates"]
        return {
            "utf8_roundtrip": True,
            "empty_session": True,
            "library_candidates": len(candidates),
            "symbol_and_footprint": sum(
                bool(c["uuid"] and c["symbol"] and c["footprint"]) for c in candidates
            ),
        }
    finally:
        if not owned():
            raise ValueError("空会话归属或路径变化，暂停自动关闭")
        query(client, "session", "close", "--session", key, "--destroy", "true")
        if sessions().get(key, {}).get("status") not in (None, "closed"):
            raise ValueError("临时 CLI 会话关闭未确认")


def diagnose(client, status):
    if not status["ready"]:
        return {"passed": False, "reason": "等待桥接就绪"}
    rows = signatures(client)
    result = {
        "passed": False,
        "signatures": rows,
        "checked": len(rows),
        "unconfirmed": [k for k, v in rows.items() if v != "通过"],
    }
    if any(
        rows[k] != "通过"
        for k in ("DMT_Project.getCurrentProjectInfo", "LIB_Device.batchSearchDevices")
    ):
        return result
    test = temporary(client)
    return dict(
        result,
        **test,
        session_closed=True,
        passed=not result["unconfirmed"] and test["symbol_and_footprint"] > 0,
    )
