"""M14 同版声明、布局、布线及发布。"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from controller import engine_digest
from copy import deepcopy

import m06
import m07
import m08
import m09
import m11
from m02 import ROOT, read_json
from m10 import digest, eligible, file_digest
from m12_archive import replace_json
from m13_runtime import LOCAL, write_session
from m14_author import SEED, declaration, generate
from m14_eda import Editor, operations, transaction

CASE = ROOT / "tests/case-14-m14-authoring"
STAGES = {
    "generate": (),
    "geometry": ("layout",),
    "wires": ("routing",),
    "build": ("finish", "before", "review", "release"),
}
KEYS = (
    "manual_review",
    "schematic",
    "pcb_preflight",
    "rigor_level",
    "requirements_baseline",
    "cli_probe",
)
VERSION = "1.0"


def input_data(board, stage):
    data = {}
    for name in STAGES[stage]:
        if name == "before" and name not in board["inputs"]:
            continue
        path = (ROOT / board["inputs"][name]).resolve()
        if path.suffix != ".json" or not path.is_relative_to(ROOT):
            raise ValueError("中间输入须为仓库内 JSON")
        data[name] = read_json(path)
    return data


def checked(out):
    if (out.get("review_ready") is not True or out.get("questions")
            or any(not isinstance(row,dict) or row.get("level")!="风险" for row in out.get("issues",[]))):
        raise ValueError(str(out.get("issues", "未放行"))[:600])
    return out


def build(state, args, data, folder):
    native = not args.example
    snap = None
    if native:
        from m08_eda import snapshot

        snap = snapshot(args.client, args.session, state["routing"]["handoff"]["M08"])
    fin = checked(
        m08.assess(state["routing"], data["finish"], snap, before=data.get("before"))
    )
    record = data["review"]
    source = m09.gate(fin, record)
    if native:
        review = m09.project_review(state, fin, record, args)
    else:
        review = m09.assess(
            fin, record, m09.Fixture(source, record["model"]), record["erc"]
        )
    if not eligible(review):
        raise ValueError("M09 未清零或检查不完整")
    state.update(finishing=fin, drc_review=review)
    request = data["release"]
    if request["data_kind"] != review["data_kind"] or not isinstance(
        request.get("selections"), list
    ):
        raise ValueError("M11 等待同版导出勾选")

    capture = {}
    from m18 import ask

    def fetch(key):
        if not native:
            raise ValueError("本例仅演示阻抗表与报告，禁止伪造制造文件")
        return m11.fetch_native(args.session, source["pcb_uuid"], key, request, capture)

    def recheck():
        if native:
            m11.live(state, args.session, args.schematic_session)

    parent = ROOT / "exports/release" if native else folder / "exports"
    release = m11.publish(
        state,
        request,
        parent,
        review["data_kind"],
        fetch,
        recheck,
        None if native else "2026-12-14T00:00:00+00:00",
        capture=capture if native else None,
        ask_manual=ask if native else None,
    )
    return {"finishing": fin, "drc_review": review, "release": release}


def verify_package(result, state):
    if not eligible(result["drc_review"]):
        raise ValueError("DRC 状态已失效")
    manifest = result["release"]
    state.update(finishing=result["finishing"], drc_review=result["drc_review"])
    if state["drc_review"]["data_kind"] == "project":
        from s10 import guard as margin_guard
        margin_guard(state)
    if manifest.get("folder"):
        folder = (ROOT / manifest["folder"]).resolve()
        base = ROOT / "exports/release" if manifest["data_kind"] == "project" else ROOT
        if not folder.is_relative_to(base.resolve()) or not folder.is_relative_to(ROOT):
            raise ValueError("交付目录越界")
        m11.verify(folder, manifest, state)
        state["release"] = m11.receipt_for(manifest)
        from s8 import remember
        remember(state, manifest)
    elif (
        manifest.get("design_digest") == m11.lineage(state)
        and manifest.get("status") == "未选任何产物"
    ):
        state["release"] = manifest
    else:
        raise ValueError("缺少有效交付记录")


def native_stage(stage, state, data, editor, args, folder):
    if stage == "geometry":
        from m06_eda import positions

        anchors = positions(args.client, args.session, editor.uuid) if editor else None
        return checked(
            m06.assess(state["pcb_preflight"], data["layout"], anchors=anchors)
        )
    if stage == "wires":
        from m07_eda import snapshot

        snap = (
            snapshot(args.client, args.session, state["layout"]["handoff"]["M07"])
            if editor
            else None
        )
        return checked(m07.assess(state["layout"], data["routing"], snap))
    return build(state, args, data, folder)


def pipeline(args, folder, progress=print):
    import task_mode
    epoch = None if args.example else task_mode.ticket()
    script = args.script.resolve()
    if not script.is_relative_to(ROOT):
        raise ValueError("声明脚本须位于工程目录")
    board, script_id = declaration(script)
    kind = "fixture" if args.example else "project"
    if board["data_kind"] != kind:
        raise ValueError("工程与测试不可混用")
    original = read_json(CASE / "upstream.json" if args.example else m11.STATE)
    if (original["schematic"]["handoff"]["next_module"] == "M15"
            and original.get("power_review") != original["pcb_preflight"]["handoff"]["M06"]["power_review"]):
        raise ValueError("M15 复核已变更，请重新执行 M05")
    state = deepcopy(original)
    upstream = {k: state[k] for k in KEYS}
    generated = generate(board, upstream)
    engine = engine_digest(ROOT)
    context = {k: original[k] for k in ("active_special_packs", "triggered_modules", "safety_scope",
               "emc_scope", "product_scope", "s7_product", "s8_rules", "power_review") if k in original}
    base = digest([VERSION, script_id, upstream, SEED])
    if not args.example:
        base = digest([base, context, engine])
    checklist = generated["auto_nc"]
    approval = digest([base, checklist])
    folder.mkdir(parents=True, exist_ok=True)
    replace_json(folder / "autoNC.json", dict(checklist, approval=approval, scope=kind))
    if epoch and not args.confirm_nc:
        task_mode.check(epoch)
        progress("全自动复核已匹配的 autoNC 表 " + approval)
    elif args.confirm_nc != approval:
        replace_json(
            folder / "state.json",
            {"complete": False, "pending": "autoNC", "approval": approval},
        )
        progress("等待抽检 autoNC.json，确认后传入 --confirm-nc " + approval)
        return {"complete": False, "approval": approval}
    uuid = state["pcb_preflight"]["handoff"]["M06"]["pcb_uuid"]
    editor = None
    if not args.example:
        if not args.session or not args.schematic_session:
            raise ValueError("需指定本版 PCB 和原理图会话")
        from m04_eda import native_check

        sch = input_data(board, "build")["review"]["schematic"]
        if (
            sch["uuid"] != state["schematic"]["handoff"]["schematic_uuid"]
            or sch["fingerprint"] != state["schematic"]["fingerprint"]
            or native_check(args.client, args.schematic_session, sch)
        ):
            raise ValueError("原理图身份、版本或 ERC 不符")
        editor = Editor(args, uuid, folder)
    files = {stage: input_data(board, stage) for stage in STAGES}
    if editor:
        from s1 import guard
        for index, data in ((6, files["geometry"]["layout"]), (7, files["wires"]["routing"]),
                            (8, files["build"]["finish"]), (9, files["build"]["review"]),
                            (11, files["build"]["release"])):
            guard(state, index, data, before_drc=True)
        from s3 import placement, routing as check_fanout, manufacture
        pre = state["pcb_preflight"]["handoff"]
        request = files["build"]["release"]
        if request.get("selections"):
            from s8 import release as supply_release
            supply = supply_release(state, request)
            if supply:
                base = digest([base, supply, (ROOT / "src/s8.py").read_text(encoding="utf8")])
            from s7 import release as security_release
            security = security_release(state, request["version"], request.get("firmware_contract"))
            if security:
                base = digest([base, security, (ROOT / "src/s7.py").read_text(encoding="utf8")])
        if pre["M07"].get("S6"):
            import s6
            topics = pre["M07"]["S6"]
            s6.placement(topics, files["geometry"]["layout"])
            s6.routing(topics, files["wires"]["routing"])
            s6.finish(topics, files["build"]["finish"])
            base = digest([base, topics, (ROOT / "src/s6.py").read_text(encoding="utf8")])
        import s4
        ports = s4.plan(pre["M06"], {**pre["M07"], "s4": pre["M07"].get("S4", {})})
        s4.placement(ports, files["geometry"]["layout"])
        s4.routing(ports, files["wires"]["routing"], pre["M06"]["networks"])
        if ports:
            base = digest([base, ports, (ROOT / "src/s4.py").read_text(encoding="utf8")])
        parts = files["geometry"]["layout"]["parts"]
        if pre["M07"].get("S5"):
            import s5
            from m06_geometry import polygon
            flex = pre["M07"]["S5"]
            flex_layout = files["geometry"]["layout"]
            s5.placement(flex, flex_layout, polygon(flex_layout["outline"]))
            s5.routing(flex, files["wires"]["routing"])
            s5.finish(flex, files["build"]["finish"], files["wires"]["routing"]["routes"])
            s5.verification(files["build"]["release"])
            base = digest([base, flex, (ROOT / "src/s5.py").read_text(encoding="utf8")])
        placement(pre["M07"].get("S3", {}), parts, pre["M06"]["pin_nets"])
        check_fanout({**pre["M06"], **pre["M07"], "parts": parts}, files["wires"]["routing"]["routes"])
        manufacture(state, files["build"]["release"])
        from s2 import guard as emc_guard
        layout = files["geometry"]["layout"]
        emc = {"geometry": emc_guard(state, 6, layout),
               "wires": emc_guard(state, 7, files["wires"]["routing"], layout)}
        base = digest([base, state.get("s1"), state.get("s2"), emc])
    if editor:
        from s10 import required, assess as audit_margins, binding
        record = files["build"]["review"].get("s10")
        if required(state) or record is not None:
            margin = audit_margins(state, record or {})
            if not margin["ready"]:
                from s10 import report
                (folder / "S10.md").write_text(report(margin), encoding="utf8")
                raise ValueError("S10 预审未通过，见流水线目录 S10.md")
            base = digest([base, binding(state, {})])
    plan_id = digest([base, files, engine])
    if editor and args.confirm_write != plan_id:
        replace_json(
            folder / "state.json",
            {"complete": False, "pending": "工程写入", "plan": plan_id},
        )
        progress(
            "等待确认试写、批量及交付范围 "
            + str(files["build"]["release"]["selections"])
            + "，传入 --confirm-write "
            + plan_id
        )
        return {"complete": False, "write_plan": plan_id}
    checkpoints = {}
    events = []
    parent = digest([base, engine])
    dirty = args.full
    for stage, data in files.items():
        replace_json(
            folder / "state.json",
            {"complete": False, "current": stage, "cache": checkpoints},
        )
        start = time.perf_counter()
        progress(stage + " 开始")
        if editor and not epoch:
            epoch=task_mode.ticket()
        task_mode.check(epoch)
        if (declaration(script)[1] != script_id or data != input_data(board, stage)
                or engine_digest(ROOT) != engine):
            raise ValueError("执行期间输入发生变化")
        if editor and read_json(m11.STATE) != original:
            raise ValueError("并发工程状态变化")
        payload = {
            "parent": parent,
            "stage": stage,
            "data": data
            if stage != "generate"
            else {"script": board, "source": upstream},
        }
        key = digest(payload)
        slot = folder / stage
        slot.mkdir(exist_ok=True)
        last = slot / "checkpoint.json"
        target = slot / "output.json"
        source = slot / "input.json"
        cached = False
        if not dirty and all(p.exists() for p in (last, target, source)):
            try:
                saved = read_json(last)
                cached = (
                    saved.get("status") == "complete"
                    and saved["key"] == key
                    and digest(read_json(source)) == key
                    and saved["sha256"] == file_digest(target)
                )
            except (KeyError, ValueError):
                cached = False
        if cached:
            result = read_json(target)
            if editor and stage == "geometry":
                from m06_eda import positions

                if (
                    positions(args.client, args.session, uuid)
                    != result["handoff"]["M07"]["native_positions"]
                ):
                    raise ValueError("缓存布局与当前工程不一致，需复核后完整重跑")
            if editor and stage == "wires":
                from m07_eda import snapshot, verify_geometry

                layout = state["layout"]["handoff"]["M07"]
                verify_geometry(
                    snapshot(args.client, args.session, layout), layout, data["routing"]
                )
            if stage == "build":
                verify_package(result, state)
                if editor:
                    m11.live(state, args.session, args.schematic_session)
        else:
            dirty = True
            replace_json(last, {"key": key, "status": "running"})
            replace_json(source, payload)
            try:
                if stage == "generate":
                    result = generated
                    result["auto_nc"]["confirmed"] = True
                    replace_json(
                        folder / "library" / (digest(result["library"]) + ".json"),
                        {"seed": SEED, "entries": result["library"]},
                    )
                else:
                    ops = []
                    if editor:
                        if stage == "geometry":
                            checked(
                                m06.assess(
                                    state["pcb_preflight"],
                                    data["layout"],
                                    anchors=data["layout"]["native_positions"],
                                )
                            )
                            ops = operations(
                                editor, stage, data["layout"], state["pcb_preflight"]
                            )
                        if stage == "wires":
                            ops = operations(
                                editor, stage, data["routing"], state["layout"]
                            )
                        if stage == "build":
                            m08.source(state["routing"], data["finish"])
                            ops = operations(
                                editor, stage, data["finish"], state["routing"]
                            )
                    task_mode.check(epoch)
                    with transaction(editor, stage, ops, epoch):
                        task_mode.check(epoch)
                        result = native_stage(stage, state, data, editor, args, folder)
                        if stage == "build":
                            verify_package(result, state)
                if editor and emc.get(stage):
                    result["S2"] = emc[stage]
                replace_json(target, result)
                replace_json(
                    last,
                    {"key": key, "status": "complete", "sha256": file_digest(target)},
                )
            except BaseException:
                replace_json(last, {"key": key, "status": "failed"})
                progress(stage + " 未通过，保留已完成阶段")
                raise
        if stage == "geometry":
            state["layout"] = result
        elif stage == "wires":
            state["routing"] = result
        parent = digest([key, result])
        checkpoints[stage] = parent
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        events.append(
            {
                "stage": stage,
                "cached": cached,
                "ms": elapsed,
                "tokens": 0
                if cached
                else (len(json.dumps(payload, ensure_ascii=False).encode()) + 3) // 4,
            }
        )
        progress(stage + (" 缓存复用" if cached else " 完成"))
    if engine_digest(ROOT) != engine or declaration(script)[1] != script_id or any(
            data != input_data(board, stage) for stage, data in files.items()):
        raise ValueError("流水线结束前输入或规则变化，请重新确认")
    summary = {
        "complete": True,
        "engine": engine,
        "version": board["version"],
        "data_kind": kind,
        "cache": checkpoints,
        "report": (folder / "Report.md").relative_to(ROOT).as_posix(),
        "drc": state["drc_review"]["drc_count"],
        "events": events,
        "manifest": state["release"].get("folder"),
        "next": "M11" if state["release"]["files"] else "M12",
    }
    if "M18" in state["release"]:
        summary["M18"] = state["release"]["M18"]
    lines = [
        "# 流水线报告 · " + board["version"],
        "",
        "范围 " + kind + "，autoNC 已确认，DRC 0 错误。",
        "",
        "阶段 | 耗时 ms | 命中缓存 | 估算 token",
        "--- | --- | --- | ---",
    ]
    lines.extend(
        f"{e['stage']} | {e['ms']} | {e['cached']} | {e['tokens']}" for e in events
    )
    image = "状态截图未请求，无法核验画布视觉效果。"
    if getattr(args, "screenshot", False):
        from m13_runtime import capture

        try:
            shot = capture(LOCAL, "用户指令")
            image = "本机截图 " + shot["timestamp"] + " · " + shot["purpose"]
            summary["screenshot"] = shot
        except (ValueError, OSError, subprocess.SubprocessError):
            image = "截图不可用，无法核验画布视觉效果。"
    lines.extend(
        [
            "",
            "按阶段 JSON 输入 UTF-8 字节数除以 4 向上取整，仅作上下文估算。",
            "",
            image,
            "",
            "交付目录 " + str(summary["manifest"] or "用户空选"),
        ]
    )
    if "M18" in summary:
        manual = summary["M18"]
        lines.append("元件功能手册 " + manual["status"] + " " +
                     (manual.get("reason") or "、".join(manual.get("files", []))))
    (folder / "Report.md").write_text("\n".join(lines) + "\n", encoding="utf8", newline="\n")
    replace_json(folder / "state.json", summary)
    if editor:
        from workflow import describe
        state["pipeline"] = summary
        describe(state,"M14",summary,True,summary["next"])
        m11.save_state(original, state)
        from postflight import offer
        return dict(summary,postflight=offer(state,args.session,args.schematic_session))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("script", type=Path, nargs="?")
    parser.add_argument("--example", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--screenshot", action="store_true")
    parser.add_argument("--confirm-nc")
    parser.add_argument("--confirm-write")
    parser.add_argument("--session")
    parser.add_argument("--schematic-session")
    args = parser.parse_args()
    args.client = "lceda-pro"
    if args.example:
        args.script = args.script or CASE / "build-Demo14-authoring.py"
        if (
            args.confirm_nc is None
            and args.script.resolve() == CASE / "build-Demo14-authoring.py"
        ):
            args.confirm_nc = read_json(CASE / "confirmation.json")["approval"]
    if not args.script:
        print("等待 M04 ERC 清零与 M05 同版工艺记录，或使用 --example")
        return 0
    folder = (
        CASE / "实际输出"
        if args.example
        else ROOT / ".eda-master/local/m14" / args.script.stem
    )
    with write_session():
        result = pipeline(args, folder, lambda text: print(text, flush=True))
    return 0 if result["complete"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
        SyntaxError,
        subprocess.SubprocessError,
    ) as error:
        sys.exit("M14 阶段中止：" + str(error))
