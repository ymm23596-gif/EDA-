"""收尾记录校验及分级复盘。"""

import interactions as qa
from math import isfinite

from m11 import rows

TEMPLATES = {
    "需求输入单": "REQ 场景 约束 验收方法",
    "ICD": "接口 协议 电平 机械约束 版本",
    "供电树预算": "电源轨 输入 输出 峰值电流 裕量",
    "器件评估表": "位号 型号 降额 库校验 证据",
    "风险登记册": "问题 等级 责任人 动作 截止日",
    "验证计划": "REQ 方法 环境 通过条件 证据",
    "样机调试记录": "样机编号 工况 测量点 实测值 结论",
    "ECO变更单": "版本 位置 原因 影响 回归证据",
    "量产发布清单": "版本 产物 SHA256 厂方确认",
    "现场失效报告": "批次 现象 复现条件 根因 纠正措施",
}
BOUNDARY = "仿真验证给定模型的理论行为，台架验证样机，生产测试验证一致性，可靠性试验支持寿命评估，认证证明适用范围内的合规性。解析估算和推算单独列示。"
MATRIX = {"M15", "M16", "M17", "S10", "S11", "S12", "S13", "S14"}
QUESTION = "是否复盘？⭐ A.复盘  B.不复盘  " + qa.OPTION + "  C.其它"


def decision(level, choice):
    choice = qa.resolve(choice, "A", "复盘有助于记录错误和改进项")
    if level not in ("L1", "L2", "L3") or choice not in (None, "A", "B", "C"):
        raise ValueError("级别或复盘选择无效")
    if level == "L3" and choice in ("B", "C"):
        raise ValueError("L3 必须复盘")
    if level == "L2" and choice is None:
        return QUESTION
    if choice == "C":
        return "等待其它复盘要求"
    return level == "L3" or choice == "A"


def table(headers, body):
    return "\n".join(
        [
            " | ".join(headers),
            " | ".join(["---"] * len(headers)),
            *[
                " | ".join(
                    str(value).replace("|", "\\|").replace("\n", " ") for value in row
                )
                for row in body
            ],
        ]
    )


def report(state, record, manifest):
    level = state["rigor_level"]
    retrospective = decision(level, record.get("choice"))
    if isinstance(retrospective, str):
        return {"question": retrospective}
    review = state["drc_review"]
    source = review["handoff"]["M12"]
    risks = record["risks"]
    if risks and not rows(risks, ("issue", "action")):
        raise ValueError("每项未决风险须有后续动作")
    pending = set(state.get("pending_risks", []) + source["risks"])
    if pending - {r["issue"] for r in risks}:
        raise ValueError("遗漏上游风险")
    headers = ["结论", "证据来源与依据"]
    if level != "L1":
        headers.extend(["置信程度", "风险等级", "验收状态"])
    conclusions = []
    if not rows(record["claims"], ("claim", "source", "evidence")):
        raise ValueError("结论缺少证据")
    for c in record["claims"]:
        kind = c["source"]
        if kind not in ("实测", "仿真", "解析估算", "推算"):
            raise ValueError("未知证据来源")
        detail = {"仿真": "tool", "解析估算": "method"}.get(kind)
        if detail and not str(c.get(detail, "") or "").strip():
            raise ValueError("须注明工具或估算方法")
        if kind in ("解析估算", "推算", "仿真") and c.get("scope", kind) != kind:
            raise ValueError("证据类别越界")
        if kind == "实测" and c.get("scope") not in (
            "台架",
            "生产测试",
            "可靠性",
            "认证",
            "软件测试",
        ):
            raise ValueError("须注明实测范围")
        row = [
            c["claim"],
            f"{kind} · {c[detail] if detail else c.get('scope', kind)} · {c['evidence']}",
        ]
        if level != "L1":
            if (
                c["confidence"] not in ("高", "中", "低")
                or c["risk"] not in ("高", "中", "低")
                or c["status"] not in ("通过", "有条件通过", "未验证")
            ):
                raise ValueError("结论四要素不全")
            row.extend([c["confidence"], c["risk"], c["status"]])
        conclusions.append(row)
    lines = [
        "# 收尾报告 · " + manifest["version"],
        "数据来源为 " + manifest["data_kind"] + "，严谨度为 " + level,
        BOUNDARY,
        table(headers, conclusions),
        "## 未决风险与后续动作",
        table(["风险", "后续动作"], [(r["issue"], r["action"]) for r in risks])
        if risks
        else "无已登记风险",
    ]
    if retrospective:
        if not rows(record["changes"], ("location", "reason")):
            raise ValueError("复盘须记录修改位置和原因")
        lines.extend(
            [
                "## 复盘",
                table(
                    ["修改位置", "原因"],
                    [(r["location"], r["reason"]) for r in record["changes"]],
                ),
            ]
        )
    templates = record.get("templates", []) if level != "L1" else []
    for name in templates:
        fields = TEMPLATES[name].split()
        lines.extend(["## " + name, table(fields, [["待填"] * len(fields)])])
    metrics = evaluation(state, record)
    errors = list(dict.fromkeys(review.get("blacklist_types", []) + record["errors"]))
    if not all(isinstance(e, str) and e.strip() for e in errors):
        raise ValueError("错误项为空")
    evolution = {
        "batch": record["batch"],
        "difficulty": record["difficulty"],
        "issues": errors,
        "improvements": [f"下一轮前置复查 · {e}" for e in errors],
        "evaluation": metrics,
    }
    if "engineering" in record:
        from engineering import closeout
        summary = closeout(record["engineering"], state, manifest)
        evolution["engineering"] = summary
        lines.extend([
            "## 额外工程复核",
            "已按本次输入重算 " + "、".join(summary["checks"]),
            "输入摘要 " + summary["input_sha256"],
            summary["evidence"],
        ])
        if "baseline_sha256" in summary:
            lines.append("对照版本输入摘要 " + summary["baseline_sha256"])
        if "covered_pct" in summary:
            lines.append(f"本次声明的需求覆盖率 {summary['covered_pct']:g}%")
    if not record["batch"] or record["difficulty"] not in (
        "入门",
        "基础",
        "中级",
        "进阶",
        "高可靠",
    ):
        raise ValueError("缺少工程批次或难度")
    return {
        "report": "\n\n".join(lines) + "\n",
        "review": retrospective,
        "evolution": evolution,
        "changes": manifest.get("changes", []),
        "compatibility": manifest.get("firmware_contract", {}),
        "risks": risks,
        "templates": templates,
    }


def evaluation(state, record):
    matrix = record.get("matrix", {})
    triggered = (
        set(record.get("triggered", []))
        | set(state.get("active_special_packs", []))
        | set(state.get("triggered_modules", []))
    )
    if set(matrix) != triggered & MATRIX:
        raise ValueError("技能矩阵与触发项不符")
    for key, item in matrix.items():
        if (
            not item["scenario"]
            or not isinstance(item["unmet"], list)
            or not item["unit"]
            or not all(isfinite(item[n]) for n in ("before", "after"))
        ):
            raise ValueError("缺少技能对标记录")
        if (
            key in ("M16", "M17")
            and state.get("module_results", {}).get(key, {}).get("complete") is not True
        ):
            raise ValueError("等待 " + key + " 完成")
    result = {"matrix": matrix}
    if record.get("comparison"):
        metrics = record["metrics"]
        for key in (
            "switches",
            "compliant",
            "erc_rounds",
            "drc_rounds",
            "calls",
            "failures",
            "interventions",
        ):
            if type(metrics[key]) is not int or metrics[key] < 0:
                raise ValueError("评测计数无效")
        if (
            not metrics["model"]
            or not metrics["status"]
            or metrics["compliant"] > metrics["switches"]
            or metrics["failures"] > metrics["calls"]
        ):
            raise ValueError("评测数据不一致")
        result["model"] = dict(
            metrics,
            compliance=metrics["compliant"] / metrics["switches"]
            if metrics["switches"]
            else None,
            failure_rate=metrics["failures"] / metrics["calls"]
            if metrics["calls"]
            else None,
        )
    return result
