"""设计完成后可选校验和电源仿真。只读工程，按任务及版本保存证据。"""

import argparse
import json
import subprocess
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import controller
import interactions as qa
import m05
import m10
import m11
import m15
import s10
import task_mode
from m02 import ROOT, read_json
from m13_runtime import LOCAL

LIMIT = "仅覆盖列明的规则、工程快照和模型工况。板厂 DFM、实物功能、热、EMC 及认证仍需独立验证。"
FAULTS = (
    OSError,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
    ArithmeticError,
    RuntimeError,
    subprocess.SubprocessError,
)
QUESTIONS = {
    "verify": "设计已完成，是否校验原理图与 PCB？",
    "simulate": "是否进行板级仿真，核对电源或指定的直流子电路？",
    "repair": "仿真或裕量检查发现问题，是否在副本中联动修改原理图和 PCB 并复验？",
}


def ready(state, scope):
    sch = state.get("schematic") or {}
    if (
        sch.get("data_kind") != "project"
        or sch.get("review_ready") is not True
        or not sch.get("handoff")
    ):
        return False
    if scope == "schematic":
        return not any(
            (state.get(k) or {}).get("review_ready")
            for k in ("pcb_preflight", "layout", "routing", "finishing", "drc_review")
        )
    r = state.get("drc_review") or {}
    f = state.get("finishing") or {}
    return (
        scope == "board"
        and m10.eligible(r)
        and r.get("data_kind") == "project"
        and f.get("data_kind") == "project"
        and f.get("review_ready") is True
        and f.get("finish_digest") == r["finish_digest"]
    )


def question(key, scope):
    title = QUESTIONS[key]
    if scope == "schematic":
        title = title.replace("原理图与 PCB", "原理图").replace(
            "原理图和 PCB", "原理图"
        )
    return qa.decorate(
        {
            "key": key,
            "subject": title,
            "options": ["是", "否", "其它"],
            "recommended": "是",
        }
    )


def decide(key, answer, scope, out):
    if answer is None and not task_mode.active():
        out["questions"].append(question(key, scope))
        return None
    if type(answer) is bool:
        return answer
    reason = {
        "verify": "核对设计与证据",
        "simulate": "按可用模型核对工况",
        "repair": "保护原件，在副本中修复并复验",
    }
    reply = qa.resolve(answer, "是", reason[key])
    if reply in ("是", "yes"):
        return True
    if reply in ("否", "no"):
        return False
    raise ValueError(f"{key} 请选择是或否，或补充具体要求后再选择")


def verify(state, scope, session=None, schematic_session=None):
    sch = state["schematic"]
    h = sch["handoff"]
    checks = []

    def add(name, ok, reason):
        checks.append(
            {
                "item": name,
                "status": "通过" if ok else "待复核",
                "detail": "" if ok else reason,
            }
        )

    issue = m05.prerequisites(sch, state.get("power_review") or {})
    add(
        "M04 ERC、封装和逐脚网表",
        not issue and not sch.get("issues") and sch["erc"].get("warnings") == 0,
        issue or "检查 ERC 明细和警告",
    )
    add(
        "方案版本",
        bool(h.get("proposal_id"))
        and h["proposal_id"] == (state.get("selection") or {}).get("confirmed_id"),
        "M02 与 M04 选型不一致",
    )
    codes = h.get("component_codes") or {}
    parts = (state.get("selection") or {}).get("parts") or []
    expected = {p["code"]: p for p in parts}
    mismatches = [
        ref
        for ref, pkg in h.get("packages", {}).items()
        if expected.get(codes.get(ref), {}).get("package") != pkg
    ]
    add(
        "M02 与 M04 位号、料号、数量和封装",
        bool(expected)
        and set(codes) == set(h.get("packages", {}))
        and not mismatches
        and Counter(codes.values()) == {k: p["quantity"] for k, p in expected.items()},
        "核对选型数量及封装，缺记录时重新生成交接。差异位号 " + str(mismatches),
    )
    req = state.get("requirements_baseline") or {}
    coverage = sch.get("req_coverage") or {}
    add(
        "需求追溯",
        bool(req) and set(req) == set(coverage) and all(coverage.values()),
        "核对 REQ 对应关系",
    )
    pins = h.get("pin_nets", {})
    invalid = [
        f"{ref}.{pin}"
        for ref, row in pins.items()
        for pin, net in row.items()
        if net is not None and net not in h.get("networks", {})
    ]
    add(
        "引脚网络引用",
        bool(pins) and all(pins.values()) and not invalid,
        "引脚缺失或网名无定义 " + str(invalid),
    )
    if scope == "board":
        f, r = state["finishing"], state["drc_review"]
        add(
            "M04 与 PCB 导入版本",
            (state.get("pcb_preflight") or {}).get("fingerprint")
            == sch.get("fingerprint"),
            "从当前原理图更新 PCB 并重检",
        )
        for k in ("pcb_preflight", "layout", "routing", "finishing", "drc_review"):
            item = state.get(k) or {}
            add(
                k,
                item.get("review_ready") is True
                and item.get("data_kind") == "project"
                and not item.get("issues"),
                "阶段证据缺失或存在未决项",
            )
        add(
            "M08 与 M09 对版、DRC 清零",
            m10.eligible(r)
            and (f.get("handoff") or {}).get("M09", {}).get("pcb_uuid") == r["pcb_uuid"]
            and f.get("finish_digest") == r["finish_digest"],
            "PCB 身份、版本或 DRC 清单不符",
        )
        try:
            s10.guard(state)
            add("S10 适用性及审查记录", True, "")
        except FAULTS as exc:
            add("S10", False, str(exc))
    release = state.get("release") or {}
    if release.get("status") == "已导出":
        try:
            m11.check_receipt(ROOT, release, state)
            add("交付文件与当前版本", True, "")
        except FAULTS as exc:
            add("交付文件", False, str(exc))
    try:
        if not schematic_session or (scope == "board" and not session):
            raise ValueError("未提供当前 CLI 会话，仅完成存档证据核对")
        if scope == "board":
            m11.live(state, session, schematic_session)
        from m04_eda import native_check

        violations = native_check(
            "lceda-pro",
            schematic_session,
            {"uuid": h["schematic_uuid"], "pages": h["page_info"]},
        )
        add("原生文档回读及 ERC", violations == [], str(violations))
    except FAULTS as exc:
        add("原生文档回读", False, str(exc))
    risks = list(state.get("pending_risks") or [])
    for key in ("schematic", "layout", "routing", "finishing", "drc_review"):
        risks.extend((state.get(key) or {}).get("risks") or [])
    return {
        "status": "所列项目通过"
        if not risks and all(c["status"] == "通过" for c in checks)
        else "待复核",
        "checks": checks,
        "risks": risks,
    }


def simulate(state, plan):
    try:
        return _simulate(state, plan)
    except FAULTS as exc:
        return {"status": "未完成", "reason": str(exc)}


def _simulate(state, plan):
    if plan is None:
        token = (state.get("power_review") or {}).get("input_id")
        if (
            isinstance(token, str)
            and len(token) == 64
            and all(c in "0123456789abcdef" for c in token)
        ):
            cache = LOCAL.parent / "m15" / token / "input.json"
            if cache.is_file():
                plan = read_json(cache)
                if m10.digest(plan) != token:
                    return {
                        "status": "未仿真",
                        "reason": "M15 输入缓存已变化，请提供同版工况",
                    }
    if plan is None:
        return {
            "status": "未仿真",
            "reason": "请用 --power 提供与 M04 同版的 M15 电源树、负载和模型参数",
        }
    if plan.get("analysis") == "s14":
        from s14 import evaluate

        return evaluate(state, plan)
    if plan.get("analysis") == "dc":
        from dc_sim import solve

        epoch = task_mode.ticket()
        return solve(state, plan, checkpoint=lambda: task_mode.check(epoch))
    if plan.get("analysis") not in (None, "power"):
        raise ValueError("工况类型未识别，请核对 analysis")
    tool = m15.discover()
    result = m15.assess(deepcopy(state), deepcopy(plan), tool)
    rows = [
        row
        for trials in result["records"].values()
        for trial in trials
        for row in trial["rows"]
    ]
    n = sum(bool(row.get("tool")) for row in rows)
    complete = bool(n) and n == len(rows) and not result["missing_models"]
    return {
        "status": "发现问题"
        if result["issues"]
        else "所列仿真工况通过"
        if complete
        else "覆盖不足",
        "evidence": tool[1] if n else "仅解析估算，未运行 SPICE",
        "spice_runs": n,
        "estimated": len(rows) - n,
        "issues": result["issues"],
        "missing_models": result["missing_models"],
        "margins": result["margins"],
        "records": result["records"],
        "plan_id": result["input_id"],
    }


def identity(state, scope):
    return m10.digest(
        [
            scope,
            controller.engine_digest(ROOT),
            task_mode.status().get("task"),
            m11.lineage(state),
            *[
                state.get(k)
                for k in ("manual_review", "power_review", "release", "pending_risks")
            ],
        ]
    )


def run(
    state,
    answers,
    *,
    scope="board",
    power=None,
    session=None,
    schematic_session=None,
    prior=None,
):
    if not ready(state, scope):
        return {"status": "等待本次设计全部完成", "questions": []}
    if not isinstance(answers, dict) or set(answers) - set(QUESTIONS):
        raise ValueError("检查选择仅允许 verify、simulate、repair")
    epoch = task_mode.ticket()
    key = identity(state, scope)
    prev = deepcopy(prior) if prior and prior.get("id") == key else {}
    out = {
        "id": key,
        "scope": scope,
        "questions": [],
        "limits": LIMIT,
        "automatic": bool(epoch),
        "time": datetime.now(UTC).isoformat(),
        "choices": {},
    }
    for name in ("verify", "simulate"):
        task_mode.check(epoch)
        value = decide(
            name, answers.get(name, prev.get("choices", {}).get(name)), scope, out
        )
        if value is None:
            continue
        out["choices"][name] = value
        if not value:
            out[name] = {"status": "已跳过"}
        elif name == "verify":
            out[name] = verify(state, scope, session, schematic_session)
        elif (
            power is None
            and name in prev
            and prev["choices"].get(name)
            and name not in answers
            and prev[name].get("status") not in ("未仿真", "未完成")
        ):
            out[name] = prev[name]
        else:
            out[name] = simulate(state, power)
    sim = out.get("simulate", {})
    if power is not None and out["choices"].get("simulate") is False:
        raise ValueError("提供工况时请同时选择 --simulate yes")
    if sim.get("issues"):
        task_mode.check(epoch)
        previous = (
            prev.get("choices", {}).get("repair")
            if prev.get("simulate") == sim
            else None
        )
        if answers.get("repair") is not None and (
            prev.get("simulate") != sim or prev.get("id") != key
        ):
            raise ValueError("先查看本版仿真问题，下一步再决定是否改图")
        repair = decide("repair", answers.get("repair", previous), scope, out)
        if repair is not None:
            out["choices"]["repair"] = repair
            if repair:
                out["eco"] = {
                    "status": "待在副本执行，原件未修改",
                    "baseline": key,
                    "issues": sim["issues"],
                    "steps": [
                        "保留原件和版本基线",
                        "M04 修改原理图并重跑 ERC",
                        "M15 复验全部异常节点",
                    ]
                    + (
                        [
                            "M05 从原理图更新 PCB",
                            "M06–M09 局部调整、重建覆铜、DFM 与 DRC",
                            "M11 重新核对交付版本",
                        ]
                        if scope == "board"
                        else []
                    ),
                }
    elif answers.get("repair") is not None:
        raise ValueError("当前没有可对应的仿真问题")
    task_mode.check(epoch)
    out["status"] = (
        "等待选择"
        if out["questions"]
        else "待改图与复验"
        if out.get("eco")
        else "选择已记录"
    )
    out["verdict"] = verdict(out)
    return out


def verdict(out):
    sim = out.get("simulate", {})
    if sim.get("issues"):
        return "发现问题"
    if out.get("questions"):
        return "待选择"
    if out.get("verify", {}).get("status") == "待复核" or sim.get("status") in (
        "未完成",
        "未仿真",
        "覆盖不足",
    ):
        return "证据不足"
    if sim.get("fault_observations"):
        return "故障影响待复核"
    if not any(out["choices"].values()):
        return "已跳过"
    return "仅所选范围通过"


def archive(path, out):
    # 历史文件只写一次。指纹用于发现文件损坏，不作为身份签名。
    result = dict(out, report=path.relative_to(ROOT).as_posix())
    checksum = m10.digest(result)
    entry = path.parent / "history" / path.stem / (checksum + ".json")
    if not entry.exists():
        task_mode.save(entry, result)
    elif read_json(entry) != result:
        raise ValueError("历史记录不一致，请先核对")
    return dict(result, checksum=checksum)


def checked_prior(path):
    if not path.is_file():
        return {}
    try:
        data = read_json(path)
        if not isinstance(data, dict) or data.get("id") != path.stem:
            return {}
        checksum = data.pop("checksum", None)
        if checksum != m10.digest(data):
            return {}
        return data
    except FAULTS:
        return {}


def history(state, scope):
    folder = ROOT / ".eda-master/local/postflight/history" / identity(state, scope)
    items = []
    for file in folder.glob("*.json"):
        try:
            row = read_json(file)
            if row.get("id") != folder.name or file.stem != m10.digest(row):
                raise ValueError("指纹不符")
            items.append(
                {
                    "time": row["time"],
                    "verdict": row["verdict"],
                    "choices": row["choices"],
                    "path": file.relative_to(ROOT).as_posix(),
                }
            )
        except FAULTS:
            items.append({"time": "", "verdict": "记录损坏", "path": file.name})
    return sorted(items, key=lambda r: r["time"])


def process(state, answers, *, scope="board", **kwargs):
    if not ready(state, scope):
        return run(state, {}, scope=scope)
    path = ROOT / ".eda-master/local/postflight" / (identity(state, scope) + ".json")
    prior = checked_prior(path)
    out = run(state, answers, scope=scope, prior=prior, **kwargs)
    if identity(read_json(m11.STATE), scope) != out["id"]:
        raise ValueError("任务或工程已改变，核对结果失效")
    if path.stem != out["id"]:
        raise ValueError("运行期间任务切换，请重新核对")
    out = archive(path, out)
    task_mode.save(path, out)
    return out


def summary_text(out):
    lines = [out["status"], out.get("verdict", "未判定")]
    for key, label in (("verify", "校验"), ("simulate", "仿真")):
        item = out.get(key, {})
        lines.append(
            label
            + " · "
            + item.get("status", "待选择")
            + " "
            + item.get("evidence", "")
            + " "
            + item.get("reason", "")
        )
        lines.extend("- " + str(issue) for issue in item.get("issues", []))
        lines.extend(
            "- " + c["item"] + " " + c["detail"]
            for c in item.get("checks", [])
            if c["status"] != "通过"
        )
    lines.extend(
        "- 故障演练 · " + msg
        for msg in out.get("simulate", {}).get("fault_observations", [])
    )
    lines.extend(
        "- 未覆盖 · " + msg for msg in out.get("simulate", {}).get("incomplete", [])
    )
    if "repair" in out.get("choices", {}):
        lines.append(
            "已申请在副本改图，待执行"
            if out["choices"]["repair"]
            else "保留当前设计，风险未解除"
        )
    return "\n\n".join(lines + [LIMIT])


def offer(state, session, schematic_session):
    out = process(state, {}, session=session, schematic_session=schematic_session)
    return {k: v for k, v in out.items() if k not in ("verify", "simulate")} | {
        "summary": summary_text(out)
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("board", "schematic"), default="board")
    for key in QUESTIONS:
        parser.add_argument("--" + key, choices=["yes", "no", "是", "否", *qa.ALIASES])
    parser.add_argument(
        "--history", action="store_true", help="仅查看同任务同版本的复核记录"
    )
    parser.add_argument("--html", action="store_true", help="生成 S14 离线报告")
    parser.add_argument("--power", type=Path)
    parser.add_argument("--session")
    parser.add_argument("--schematic-session")
    parser.add_argument("--end", action="store_true", help="结束不走 M12 的独立任务")
    a = parser.parse_args()
    if a.history:
        if (
            any(getattr(a, k) is not None for k in QUESTIONS)
            or a.power
            or a.end
            or a.html
        ):
            parser.error("--history 仅读取记录，请勿同时指定动作")
        print(
            json.dumps(
                history(read_json(m11.STATE), a.scope), ensure_ascii=False, indent=2
            )
        )
        return 0
    from m13_runtime import write_session

    with write_session():
        answers = {k: getattr(a, k) for k in QUESTIONS if getattr(a, k) is not None}
        if a.power and not a.power.resolve().is_relative_to(ROOT):
            parser.error("仿真工况须在工作目录内")
        plan = read_json(a.power) if a.power else None
        out = process(
            read_json(m11.STATE),
            answers,
            scope=a.scope,
            power=plan,
            session=a.session,
            schematic_session=a.schematic_session,
        )
        if a.html:
            if out.get("simulate", {}).get("analysis") == "s14":
                from s14_report import export

                out["html"] = export(out["simulate"])
            else:
                out["html_note"] = "未生成 S14 数据，未导出 HTML"
        if a.end and out["status"] == "选择已记录":
            task_mode.switch("end")
        print(json.dumps(out, ensure_ascii=False, indent=2))
        if out["status"] != "选择已记录":
            return 2
        return 3 if out["verdict"] in ("发现问题", "证据不足", "故障影响待复核") else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except FAULTS as exc:
        raise SystemExit(str(exc)) from exc
