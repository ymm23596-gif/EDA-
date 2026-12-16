"""M09 DRC 闭环、检查清单和 M12 风险交接。"""

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile

from shapely.affinity import translate

from m02 import ROOT, read_json, text_value
from m04_eda import native_check
from m06_geometry import polygon, xy
from m08_eda import snapshot
from m09_eda import Native, identifier
from m10 import OPTIONS, QUESTION

# 编号对应模块正文的组内顺序。L1 复核三个组的核心项目。
CORE = {1: {1, 2, 3, 4, 5, 6, 7, 10}, 3: {1, 2, 3, 4, 6, 9, 10, 11, 13}, 4: {1, 2, 3, 9}}
NOTICE = "DRC 清零后仍须复核回流、拓扑、散热和 EMC。执行 K0～K23、人工复查、可用时的仿真和打样测试，L2/L3 用 K25 验证矩阵补证。"


def catalog():
    body = (ROOT / "modules/M09.md").read_text(encoding="utf-8")
    groups = {}
    for g, icon in enumerate("①②③④⑤", 1):
        row = next(line.strip() for line in body.splitlines() if line.strip().startswith(icon))
        title, items = row[1:].split("：", 1)
        for i, item in enumerate(items.rstrip("。").split("｜"), 1):
            groups[f"{g}.{i}"] = (title, item)
    line = next(line for line in body.splitlines() if line.startswith("4.现象"))
    hints = dict(pair.split("→", 1) for pair in line.split("：", 1)[1].rstrip("。").split("｜"))
    return groups, hints


class Fixture:
    """按当前坐标重算丝印碰撞，修复目标来自已验收的基线。"""

    def __init__(self, s, model):
        self.base = {t["text"]: t for t in s["silk"]}
        self.offsets = deepcopy(model["offsets"])
        self.obstacles = model["obstacles"]
        self.s = s
        self.other = model.get("other_errors", [])

    def scan(self):
        rows = list(self.other)
        for name, delta in sorted(self.offsets.items()):
            shape = translate(polygon(self.base[name]["box"]), *xy(delta))
            for pad in self.obstacles:
                if self.base[name]["side"] == pad["side"] and shape.intersects(polygon(pad["box"])):
                    rows.append(
                        {
                            "rule": "丝印压焊盘",
                            "text": name,
                            "pad": pad["ref"],
                            "xy": list(shape.centroid.coords[0]),
                        }
                    )
        return rows

    def repair(self, e):
        if not isinstance(e, dict) or e.get("rule") != "丝印压焊盘" or e.get("text") not in self.offsets:
            return None
        name = e["text"]
        old = self.offsets[name]
        self.offsets[name] = [0, 0]
        if e in self.scan() or old == [0, 0]:
            self.offsets[name] = old
            return None
        return {
            "type": e["rule"],
            "location": name + "/" + e["pad"],
            "cause": "丝印占用框与焊盘相交",
            "before": old,
            "after": [0, 0],
        }


def close_loop(engine):
    rounds, fixes = [], []
    seen = set()
    while True:
        errors = engine.scan()
        if not isinstance(errors, list):
            raise TypeError("DRC 未返回详细数组")
        rounds.append(deepcopy(errors))
        if not errors:
            break
        stamp = tuple(sorted(identifier(e) for e in errors))
        if stamp in seen or (len(rounds) > 1 and len(errors) >= len(rounds[-2])):
            break
        seen.add(stamp)
        for e in errors:
            fix = engine.repair(e)
            if fix:
                fixes.append(dict(fix, error=e, round=len(rounds)))
                break
        else:
            break
    return rounds, fixes


def add_type(root, name):
    database = root / ".eda-master/local/knowledge.sqlite3"
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,content TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO entries(kind,content) SELECT 'blacklist', ? WHERE NOT EXISTS "
            "(SELECT 1 FROM entries WHERE kind='blacklist' AND content=?)",
            (name, name),
        )


def file_ok(root, ref):
    if not isinstance(ref, dict) or not text_value(ref.get("path")):
        return False
    p = (root / ref["path"]).resolve()
    return (
        not Path(ref["path"]).is_absolute()
        and p.is_relative_to(root.resolve())
        and p.is_file()
        and p.stat().st_size > 0
        and hashlib.sha256(p.read_bytes()).hexdigest() == ref.get("sha256")
    )


def gate(u, r):
    if u.get("review_ready") is not True or u.get("issues") or not u.get("handoff"):
        raise ValueError("等待 M08 放行")
    s = u["handoff"]["M09"]
    if (
        r["data_kind"] not in ("fixture", "project")
        or r["data_kind"] != u["data_kind"]
        or r["finish_digest"] != s["finish_digest"]
        or u["finish_digest"] != s["finish_digest"]
        or not text_value(s["finish_digest"])
        or r["pcb_uuid"] != s["pcb_uuid"]
        or s["rigor_level"] not in ("L1", "L2", "L3")
        or type(r["high_voltage"]) is not bool
    ):
        raise ValueError("M08 交接类别、级别或版本不符")
    return s


def assess(u, r, engine, erc, *, root=ROOT, final_check=None, remember=None, teach=False, prior_erc=()):
    s = gate(u, r)
    kind = u["data_kind"]
    if kind == "project" and final_check is None:
        raise ValueError("工程需要同版原生最终复核")
    groups, hints = catalog()
    rounds, fixes = close_loop(engine)
    known = {identifier(f["error"]): f["type"] for f in fixes}
    names = set()
    pending_diagnoses = []
    for errors in rounds:
        for e in errors:
            name = known.get(identifier(e)) or (
                e.get("rule") or e.get("ruleName") if isinstance(e, dict) else None
            )
            name = name or r.get("diagnoses", {}).get(identifier(e), {}).get("type")
            if text_value(name):
                if remember and name not in names:
                    remember(name)
                names.add(name)
            elif identifier(e) not in pending_diagnoses:
                pending_diagnoses.append(identifier(e))
    issues = []
    if pending_diagnoses:
        issues.append("待依据原生违规确定错误类型并登记黑名单")
    if rounds[-1]:
        issues.append("DRC 尚有未解决违规")
    if final_check:
        try:
            if not final_check():
                issues.append("最终快照与 M08 验收版本不一致")
        except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
            issues.append(f"最终快照需复核：{exc}")
    if not isinstance(erc, list):
        raise TypeError("缺 ERC 详细数组")
    warnings = []
    for v in erc:
        if isinstance(v, dict) and v.get("type") == "warn":
            ack = r.get("erc_confirmations", {}).get(identifier(v))
            warnings.append({"violation": v, "confirmation": ack})
            if not text_value(ack):
                issues.append("ERC 警告待逐条确认")
        else:
            issues.append("ERC 存在错误或未知级别")
    if warnings:
        issues.append("原理图清单要求再次 ERC 达到零警告")
    earlier = []
    for prior in prior_erc:
        if isinstance(prior, dict) and prior.get("type") == "warn" and prior not in erc:
            ref = r.get("erc_confirmations", {}).get(identifier(prior))
            earlier.append({"violation": prior, "confirmation": ref})
            if not text_value(ref):
                issues.append("已消除的 ERC 警告缺逐条确认依据")
    checked = {}
    for k, (section, item) in groups.items():
        g, i = map(int, k.split("."))
        if s["rigor_level"] == "L1" and i not in CORE.get(g, set()):
            continue
        entry = r["checks"].get(k, {})
        ref = entry.get("evidence")
        ok = text_value(ref) if kind == "fixture" else file_ok(root, ref)
        status = entry.get("status")
        applicable = status == "pass"
        if not applicable:
            # 仅条件项可注明不适用，高压项目必须逐项审核。
            conditional = (
                k in {"2.2", "3.8", "3.12", "4.5", "5.4", "5.6"} or k == "4.7" and not r["high_voltage"]
            )
            ok = ok and status == "na" and conditional and text_value(entry.get("reason"))
        if k == "4.7" and r["high_voltage"]:
            ok = ok and all(
                text_value(entry.get("details", {}).get(x))
                for x in ("隔离带", "爬电", "保护地", "安规器件")
            )
        if k == "4.10":
            ok = ok and all(
                (text_value(v) if kind == "fixture" else file_ok(root, v))
                for v in (entry.get("files", {}).get(t) for t in ("Gerber", "钻孔", "坐标", "BOM"))
            )
        if k == "1.1" and erc:
            ok = False
        checked[k] = {
            "section": section,
            "item": item,
            "status": status if ok else "pending",
            "evidence": ref,
            "reason": entry.get("reason"),
        }
        if not ok:
            issues.append(k + " " + item)
    hints_used = {sym: hints[sym] for sym in r.get("symptoms", []) if sym in hints}
    if any(f["type"] in ("丝印压焊盘", "丝印位置偏移") for f in fixes):
        hints_used["印刷模糊"] = hints["印刷模糊"]
    for e in (violation for row in rounds for violation in row):
        for sym, action in hints.items():
            if sym in str(e):
                hints_used[sym] = action
    ready = not issues
    risks = s["risks"] + r["risks"]
    if s.get("S5"):
        risks.append("S5 挠曲寿命及组装后阻抗须单独核对实测报告")
    return {
        "data_kind": kind,
        "review_ready": ready,
        "pcb_uuid": s["pcb_uuid"],
        "finish_digest": s["finish_digest"],
        "rounds": rounds,
        "repairs": fixes,
        "blacklist_types": sorted(names),
        "pending_diagnoses": pending_diagnoses,
        "erc": {"violations": erc, "warnings": warnings, "resolved_warnings": earlier},
        "drc_count": len(rounds[-1]),
        "checks": checked,
        "issues": issues,
        "notice": NOTICE,
        "hints": hints_used,
        "teaching": fixes if teach else [],
        "confirmation": "DRC 0错误确认" if ready else None,
        "handoff": {
            "M10":{"question":QUESTION,"options":OPTIONS},
            **({"S5": s["S5"]} if s.get("S5") else {}),
            **({"S6": s["S6"]} if s.get("S6") else {}),
            "M12": {"risks": risks, "finish_digest": s["finish_digest"]},
            "next": ["M10", "M11"],
            "required_review": "S10" if s["rigor_level"] != "L1" else None,
        }
        if ready
        else None,
    }


def report(out):
    title = out["confirmation"] or "DRC 待处理"
    scope = "合成案例" if out["data_kind"] == "fixture" else "工程检查"
    lines = [
        f"# {title} · {scope}",
        "",
        f"PCB {out['pcb_uuid']}，检查轮次的违规数为 "
        + " → ".join(str(len(rows)) for rows in out["rounds"])
        + "。",
        "",
        out["notice"],
        "",
    ]
    section = None
    for k, row in out["checks"].items():
        if section != row["section"]:
            section = row["section"]
            lines.extend(["", "## " + section, ""])
        label = {"pass": "[x]", "na": "[x]", "pending": "[ ]"}[row["status"]]
        why = "（不适用，" + row["reason"] + "）" if row["status"] == "na" else ""
        lines.append(f"- {label} {k} {row['item']}{why}")
    if out["teaching"]:
        lines.extend(["", "## DRC 病因解析卡", ""])
        for fix in out["teaching"]:
            lines.append(f"- {fix['location']}　{fix['cause']}。{fix['before']} → {fix['after']}。")
    for sym, hint in out["hints"].items():
        lines.append(f"- {sym}　{hint}")
    for issue in out["issues"]:
        lines.append("- 待处理　" + issue)
    if out["review_ready"]:
        if out["handoff"].get("S10"):
            from s10 import report as margin_report
            margin = out["handoff"]["S10"]
            lines += ["", margin_report(margin)]
            if not margin["ready"]:
                return "\n".join(lines)
        offer=out["handoff"]["M10"]
        lines.extend(["",offer["question"],"、".join(offer["options"])])
    return "\n".join(lines)


def project_review(state, u, r, args, teach=False):
    from s1 import guard
    guard(state, 9, r, before_drc=True)
    s = gate(u, r)
    routing = state["routing"]
    sch = state["schematic"]
    if sch["handoff"].get("S11"):
        from m05_eda import readback
        from s11_rules import verify
        verify(sch, s["pcb_uuid"], state["pcb_preflight"]["handoff"].get("S11"),
               readback(args.client, args.session, s["pcb_uuid"]))
    if (
        not all(
            x.get("review_ready") is True and x.get("data_kind") == "project" for x in (routing, sch)
        )
        or routing["routing_digest"] != s["routing_digest"]
        or s["rigor_level"] != state["rigor_level"]
        or r["schematic"]["uuid"] != sch["handoff"]["schematic_uuid"]
        or r["schematic"]["fingerprint"] != sch["fingerprint"]
    ):
        raise ValueError("工程版本需重新核对")
    erc = native_check(args.client, args.schematic_session, r["schematic"])
    engine = Native(args.client, args.session, s)

    def current():
        snap = snapshot(args.client, args.session, routing["handoff"]["M08"])
        return snap["sha256"] == s["readback_sha256"] and not snap["data"]["violations"]

    out = assess(
        u,
        r,
        engine,
        erc,
        final_check=current,
        remember=lambda name: add_type(ROOT, name),
        teach=teach,
        prior_erc=sch["erc"]["violations"],
    )
    if out["review_ready"]:
        guard(state, 9, r)
        from m11_source import sources
        pages = r["schematic"]["pages"]
        def revision_sources():
            return sources(args.client, args.session, args.schematic_session, s["pcb_uuid"], pages)
        sealed = revision_sources()
        if native_check(args.client, args.schematic_session, r["schematic"]) or not current() or revision_sources() != sealed:
            raise ValueError("清零与封存之间工程发生变化")
        out["handoff"]["M11"] = {"sources": sealed, "pages": [{"uuid": p["uuid"]} for p in pages]}
        from s10 import attach
        attach(state, out, r.get("s10"), ROOT / "docs/报告/S10")
        if sch["handoff"].get("S12"):
            from s12 import stamp
            out["handoff"]["S12"] = stamp(dict(state,finishing=u),out,sch["handoff"]["S12"])
        if sch["handoff"].get("S13") and out["handoff"].get("S10",{}).get("ready"):
            from s13 import regression
            out["handoff"]["S13"] = regression(dict(state,finishing=u),out)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("record", type=Path, nargs="?")
    p.add_argument("--example", type=Path)
    p.add_argument("--session")
    p.add_argument("--schematic-session")
    p.add_argument("--client", default="lceda-pro")
    p.add_argument("--teach", action="store_true")
    p.add_argument("--report", action="store_true")
    p.add_argument("--lookup", nargs="?", const="全部")
    args = p.parse_args()
    if args.lookup:
        hints = catalog()[1]
        print(
            json.dumps(
                hints if args.lookup == "全部" else hints[args.lookup], ensure_ascii=False, indent=2
            )
        )
        return 0
    statepath = ROOT / ".eda-master/state.json"
    state = read_json(statepath)
    if args.example:
        u = read_json(args.example)
        u = u.get("fixture", u)
        if u["data_kind"] != "fixture" or args.session or args.schematic_session:
            p.error("离线案例需要 fixture")
    else:
        u = state["finishing"]
        if u.get("review_ready") is not True:
            print(
                json.dumps({"stage": "等待实际工程 M08 放行", "review_ready": False}, ensure_ascii=False)
            )
            return 2 if args.record else 0
        if u["data_kind"] != "project" or not args.session or not args.schematic_session:
            p.error("工程需要原生 PCB 和原理图会话")
    if not args.record:
        p.error("需要 M09 检查记录")
    r = read_json(args.record)
    s = gate(u, r)
    teach = args.teach or "边教边做" in state["collaboration_mode"]
    if args.example:
        engine = Fixture(s, r["model"])
        out = assess(u, r, engine, r["erc"], teach=teach)
    else:
        out = project_review(state, u, r, args, teach)
        if state != read_json(statepath):
            raise ValueError("检查期间工程状态变化，需重读")
        state["drc_review"] = out
        with NamedTemporaryFile(mode="w", encoding="utf8", dir=statepath.parent, delete=False) as tmp:
            json.dump(state, tmp, ensure_ascii=False, indent=2)
            tmp.write("\n")
        os.replace(tmp.name, statepath)
    print(report(out) if args.report else json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["review_ready"] and out["handoff"].get("S10", {}).get("ready", True) else 2


if __name__ == "__main__":
    try:
        from m13_runtime import write_session
        with write_session():
            sys.exit(main())
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as exc:
        print(f"M09 输入或接口异常：{exc}", file=sys.stderr)
        sys.exit(1)
