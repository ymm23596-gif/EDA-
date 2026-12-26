"""M02～M09 工程交接。只接收当前进程校验器生成的结果，不接受外部放行 JSON。"""

import json
import os
from copy import deepcopy
from datetime import datetime
from tempfile import TemporaryDirectory

from m02 import read_json
from m10 import digest
from m13_runtime import write_session

STAGES = {
    2: "selection",
    3: "manual_review",
    4: "schematic",
    5: "pcb_preflight",
    6: "layout",
    7: "routing",
    8: "finishing",
    9: "drc_review",
}


def arguments(parser):
    parser.allow_abbrev = False
    parser.add_argument(
        "--record",
        dest="record_state",
        action="store_true",
        help="记录本次工程检查，并使受影响的下游旧结论失效",
    )
    args = parser.parse_args()
    if args.record_state and any(
        getattr(args, key, None) is not None and getattr(args, key) is not False
        for key in ("example", "snapshot", "library", "pdf", "recall", "k14")
    ):
        parser.error("--record 只能用于实际工程的完整检查")
    return args


def invalidate_after(state, n):
    for stage, name in STAGES.items():
        if stage > n:
            state[name] = {"review_ready": False, "handoff": None, "status": f"等待重跑 M{stage:02}"}
    if n < 3:
        state.update(datasheets_read=[], library_checks={})
    if n <= 4:
        state["power_review"] = {"review_ready": False}
    state["enclosure"] = {"complete": False, "files": []}
    state["release"] = {"status": "上游检查变化，待重新发布", "files": []}
    state["pipeline"] = {"complete": False}
    for key in ("closeout", "final_commit_ref", "project_baseline_commit", "release_selection"):
        state.pop(key, None)
    for key in ("S7", "M16", "M17"):
        if key in state.get("module_results", {}):
            state["module_results"].pop(key)


def blocking(stage, item):
    return bool(item.get("questions") or any(
        stage != 6 or not isinstance(row,dict) or row.get("level") != "风险"
        for row in item.get("issues",[])
    ))


def advance(previous, n, result):
    if not previous.get("requirements_baseline") or result.get("data_kind") != "project":
        raise ValueError("需要已确认的工程基线，案例不得写入工程状态")
    if previous.get("active_module") not in (None, f"M{n:02}"):
        raise ValueError("有其他模块处于活动状态")
    if type(n) is not int or n not in STAGES:
        raise ValueError("未知的工程阶段")
    if result.get("review_ready") is True and blocking(n,result):
        raise ValueError("仍有未解决问题，不能放行")
    if n > 2:
        prior = previous[STAGES[n - 1]]
        if prior.get("data_kind") != "project" or prior.get("review_ready") is not True or blocking(n-1,prior):
            raise ValueError("缺少上游工程放行记录")
    if n in (3, 4) and result["review_ready"]:
        key = result["proposal_id"] if n == 3 else result["handoff"]["proposal_id"]
        if not key or key != previous["selection"]["confirmed_id"]:
            raise ValueError("选型版本变化")
    ready = result["review_ready"]
    if type(ready) is not bool or ready and not result.get("handoff"):
        raise ValueError("检查结果或交接不完整")
    item = deepcopy(result)
    successor = f"M{n + 1:02}"
    if n == 2:
        if ready and (result["issues"] or result["questions"] or not result["proposal_id"]):
            raise ValueError("选型仍有未决项")
        item.update(
            result["handoff"],
            parts=result["card"]["selections"],
            inventory_verified=ready,
            confirmed_id=result["proposal_id"] if ready else None,
        )
    if n == 4 and ready:
        from schematic_style import STYLES

        wiring = item["handoff"].get("wiring") or {}
        if (wiring.get("choice") not in STYLES or wiring.get("style") not in STYLES[:3]
                or {ref: {num: pin.get("net") for num, pin in row.items()}
                    for ref, row in wiring.get("pins", {}).items()} != item["handoff"].get("pin_nets")):
            raise ValueError("原理图画法缺失或逐脚计划与网表不一致")
        erc = item["erc"]
        if (
            erc.get("origin") != "SCH_Drc.check"
            or type(erc.get("errors")) is not int
            or erc["errors"] != 0
            or not item.get("fingerprint")
            or not item["handoff"].get("pin_nets")
            or any(v.get("type") != "warn" for v in erc["violations"])
        ):
            raise ValueError("原生 ERC 或逐脚交接不完整")
        successor = item["handoff"]["next_module"]
    if n == 5:
        from m05 import prerequisites

        reason = prerequisites(prior, previous.get("power_review", {}))
        if reason or item.get("fingerprint") != prior["fingerprint"]:
            raise ValueError(reason or "原理图版本变化")
    if n >= 5 and ready:
        # 各阶段的摘要描述不同对象，必须另外检查同一个板号和同一严谨度。
        current = item if n == 9 else item["handoff"].get(f"M{n + 1:02}") or {}
        uuid = current.get("pcb_uuid")
        level = previous.get("rigor_level")
        if not isinstance(uuid, str) or not uuid.strip() or level not in ("L1", "L2", "L3"):
            raise ValueError("缺少 PCB 身份或工程等级")
        if n < 9 and current.get("rigor_level") != level:
            raise ValueError("PCB 交接等级与工程不符")
        if n >= 6:
            for stage in range(5, n):
                source = (previous[STAGES[stage]].get("handoff") or {}).get(f"M{stage + 1:02}") or {}
                if source.get("pcb_uuid") != uuid or source.get("rigor_level") != level:
                    raise ValueError("PCB 板号或工程等级发生变化，请从 M05 重新核对")
    if n >= 6 and ready:
        key = {6: "fingerprint", 7: "layout_digest", 8: "routing_digest", 9: "finish_digest"}[n]
        if not item.get(key) or item[key] != prior.get(key):
            raise ValueError("上下游工程指纹不符")
    if n == 9 and ready:
        from m10 import eligible

        if not eligible(item):
            raise ValueError("DRC 证据不全")
        from s10 import guard

        try:
            guard(dict(previous, drc_review=item))
        except ValueError:
            ready = False
        targets = item["handoff"].get("next", ["M10", "M11"])
        if isinstance(targets, str):
            targets = [targets]
        if not ready or "S10" in targets:
            ready, successor = False, "S10"
        else:
            successor = " 或 ".join(targets)
    if n == 9 and not ready and successor != "S10":
        successor = "M09"
    state = deepcopy(previous)
    if digest(state.get(STAGES[n])) == digest(item):
        current = state.get("workflow") or {}
        if n != 9 or (current.get("ready") is ready and current.get("next") == successor):
            return state
        # 旧版看板可能把 S10 待审显示为通过。修正显示时保留有效交付记录。
        if ready:
            return describe(state, "M09", item, ready, successor)
    invalidate_after(state, n)
    state[STAGES[n]] = item
    if n == 3:
        state.update(datasheets_read=item["datasheets_read"], library_checks=item["library_checks"])
    return describe(state, f"M{n:02}", item, ready, successor)


def describe(state, module, item, ready, successor):
    if not ready and successor != "S10":
        successor = module
    summary = f"{module} " + ("检查通过" if ready else "未放行") + f"，下一步 {successor}"
    state.update(
        active_module=None,
        stage=summary,
        updated_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        workflow=dict(
            module=module, ready=ready, next=successor, digest=digest(item), summary=summary
        ),
    )
    return state


def render_handoff(old, message):
    marker = "<!-- workflow -->"
    # 只维护程序自有段，保留用户的其余交接内容。
    parts = old.split(marker)
    if len(parts) not in (1, 3):
        raise ValueError("交接标记不成对")
    updated = (
        parts[0].rstrip()
        + "\n\n"
        + marker
        + "\n\n"
        + message["summary"]
        + "。检查指纹 "
        + message["digest"]
        + "。\n\n"
        + marker
    )
    updated += parts[2] if len(parts) == 3 else "\n"
    return updated


def persist(root, previous, state, *, handoff=None):
    directory = root / ".eda-master"
    path, notes = directory / "state.json", directory / "handoff.md"
    baseline = digest(previous)
    if digest(read_json(path)) != baseline:
        raise ValueError("检查期间状态已改变，请重新检查")
    if digest(state) == baseline and handoff is None:
        return
    old = notes.read_text(encoding="utf8")
    backup = directory / "local/checkpoints"
    backup.mkdir(parents=True, exist_ok=True)
    snapshot = {"state": previous, "handoff": old}
    copy = backup / (digest(snapshot) + ".json")

    def encode(obj):
        return json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n"

    if handoff is not None:
        expected, updated = handoff
        if old != expected:
            raise ValueError("交接备忘已变化，请重新检查")
    elif state.get("workflow") and state["workflow"] != previous.get("workflow"):
        updated = render_handoff(old, state["workflow"])
    else:
        updated = old
    with TemporaryDirectory(dir=directory) as td:
        from pathlib import Path

        temp = Path(td)
        if not copy.exists():
            (temp / "backup").write_text(encode(snapshot), encoding="utf8", newline="\n")
            os.replace(temp / "backup", copy)
        if digest(read_json(copy)) != digest(snapshot):
            raise ValueError("交接备份校验失败")
        (temp / "state").write_text(encode(state), encoding="utf8", newline="\n")
        (temp / "notes").write_text(updated, encoding="utf8", newline="\n")
        (temp / "before").write_bytes(notes.read_bytes())
        if digest(read_json(path)) != baseline or notes.read_text(encoding="utf8") != old:
            raise ValueError("写入前发现状态或交接已改变")
        if updated == old:
            os.replace(temp / "state", path)
            return
        os.replace(temp / "notes", notes)
        try:
            os.replace(temp / "state", path)
        except OSError:
            os.replace(temp / "before", notes)
            raise


def record(root, previous, n, result):
    with write_session(root / ".eda-master/local/m13"):
        persist(root, previous, advance(previous, n, result))
