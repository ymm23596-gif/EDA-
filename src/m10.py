"""M10 可选外壳设计。只在同版清零、完成与明确选择后生成。"""

import interactions as qa
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from m02 import ROOT, read_json, text_value

QUESTION = "原理图和PCB已全部完成且无错误，需要画3D外壳吗？"
OPTIONS = qa.options(["卡扣 ⭐", "螺丝柱", "滑轨", "不需要", "其它"])
METHODS = {"卡扣": "snap", "螺丝柱": "screw", "滑轨": "rail"}


def eligible(review):
    from m09_scope import complete
    if not isinstance(review,dict) or review.get("review_ready") is not True or not complete(review):
        return False
    erc = review.get("erc") or {}
    history = review.get("rounds") or []
    return bool(
        review.get("review_ready") is True
        and review.get("confirmation") == "DRC 0错误确认"
        and type(review.get("drc_count")) is int
        and review["drc_count"] == 0
        and isinstance(history, list)
        and history
        and all(isinstance(row,list) for row in history)
        and history[-1] == []
        and type(erc.get("errors",0)) is int and erc.get("errors",0)==0
        and erc.get("violations") == []
        and erc.get("warnings") == []
        and not review.get("issues")
        and bool(review.get("checks"))
        and all(c.get("status") in ("pass", "na") for c in review["checks"].values())
        and (review.get("handoff") or {}).get("M12", {}).get("finish_digest")
        == review.get("finish_digest")
        and text_value(review.get("finish_digest"))
        and text_value(review.get("pcb_uuid"))
    )


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def file_digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(review, record, parent):
    kind = review.get("data_kind")
    result = {"data_kind": kind, "complete": False, "files": []}
    if not eligible(review):
        return dict(result, status="等待 M09 全部完成、ERC 和 DRC 清零")
    if record is None and kind=="project" and qa.mode.active():
        record=dict(data_kind=kind, pcb_uuid=review["pcb_uuid"],finish_digest=review["finish_digest"],choice="不需要")
    if record is None:
        return dict(result, status="等待外壳选择", question=QUESTION, options=OPTIONS)
    if (
        kind not in ("fixture", "project")
        or record["data_kind"] != kind
        or record["pcb_uuid"] != review["pcb_uuid"]
        or record["finish_digest"] != review["finish_digest"]
    ):
        raise ValueError("工程身份或 M09 版本不符")
    choice = qa.resolve(record["choice"], "卡扣", "优先采用免工具装配的推荐方案")
    if choice == "不需要":
        return dict(
            result,
            status="已跳过",
            choice=choice,
            finish_digest=review["finish_digest"],
            pcb_uuid=review["pcb_uuid"],
            handoff={"next": "M11"},
        )
    if choice == "其它" and record.get("mechanism") not in METHODS:
        return dict(
            result, status="等待自定义固定方式及尺寸", detail=record.get("detail"), options=OPTIONS
        )
    mechanism = METHODS[record["mechanism"] if choice == "其它" else choice]
    if review["handoff"].get("S5"):
        from s5 import refs
        refs(record.get("s5", {}), "bend_clearance_ref")
    formats = record.get("formats")
    if qa.delegated(formats) or (isinstance(formats,list) and len(formats)==1 and qa.delegated(formats[0])):
        qa.resolve("随便", "暂不导出", "未指定需要的外壳文件")
        return dict(result, status="暂不导出", choice=choice)
    if not formats:
        return dict(result, status="等待导出格式选择", options=qa.options(["STL", "3MF", "STEP"]))
    if (
        not isinstance(formats, list)
        or len(set(formats)) != len(formats)
        or set(formats) - {"stl", "3mf", "step"}
    ):
        raise ValueError("导出格式无效")
    variant = review["handoff"].get("S12")
    token = digest({"record": record, "generator": 2, **({"s12_id":variant["id"]} if variant else {})})
    dest = parent / ("Case" + token[:16])
    expected = {name + "." + fmt for name in ("Base", "Lid") for fmt in formats}
    if dest.exists():
        existing = read_json(dest / "Manifest.json")
        if (
            existing.get("model_digest") != token
            or existing.get("complete") is not True
            or existing.get("finish_digest") != review["finish_digest"]
            or {f["name"] for f in existing["files"]} != expected
            or any(
                f["path"] != (dest / f["name"]).relative_to(ROOT).as_posix()
                or file_digest(dest / f["name"]) != f["sha256"]
                for f in existing["files"]
            )
        ):
            raise ValueError("已有外壳包发生变化")
        return existing
    from m10_export import export
    from m10_model import design, volume

    shapes, summary = design(record["model"], mechanism)
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as temp:
        folder = Path(temp) / "Package"
        folder.mkdir()
        for name, body in shapes.items():
            export(body, name, formats, folder)
        files = [
            {
                "name": p.name,
                "path": (dest / p.name).relative_to(ROOT).as_posix(),
                "bytes": p.stat().st_size,
                "sha256": file_digest(p),
            }
            for p in sorted(folder.iterdir())
        ]
        out = dict(
            result,
            complete=True,
            status="已导出并读回",
            model_digest=token,
            finish_digest=review["finish_digest"],
            pcb_uuid=review["pcb_uuid"],
            choice=choice,
            model=summary,
            files=files,
            volumes_mm3={name: round(volume(body), 4) for name, body in shapes.items()},
            handoff={"next": "M11"},
        )
        (folder / "Manifest.json").write_text(
            json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
        folder.rename(dest)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("record", type=Path, nargs="?")
    p.add_argument("--example", type=Path, metavar="M09")
    p.add_argument("--layout", type=Path, help="同版 M06 布局记录")
    p.add_argument("--session", help="项目 PCB 会话")
    args = p.parse_args()
    statepath = ROOT / ".eda-master/state.json"
    state = read_json(statepath)
    record = read_json(args.record) if args.record else None
    if args.example:
        review = read_json(args.example)
        review = review.get("fixture", review)
        if review.get("data_kind") != "fixture" or args.session or args.layout:
            p.error("案例模式需要合成记录")
        parent = ROOT / "tests/case-10-m10-enclosure/实际输出"
    else:
        review = state["drc_review"]
        parent = ROOT / "exports/enclosure"
        if eligible(review):
            from s10 import guard as margin_guard
            margin_guard(state)
            from s13 import guard as transfer_guard
            transfer_guard(state)
            if record and record.get("choice") != "不需要":
                from s1 import guard
                guard(state, 10, record)
            fin = state["finishing"]
            if (
                review.get("data_kind") != "project"
                or fin.get("review_ready") is not True
                or fin.get("finish_digest") != review["finish_digest"]
            ):
                raise ValueError("工程版 M08、M09 记录不一致")
            saved = state.get("enclosure", {})
            if saved.get("s12_id") != (review["handoff"].get("S12") or {}).get("id"):
                saved = {}
            if (
                record is None
                and saved.get("finish_digest") == review["finish_digest"]
                and saved.get("pcb_uuid") == review["pcb_uuid"]
                and (saved.get("complete") or saved.get("status") == "已跳过")
            ):
                print(json.dumps(saved, ensure_ascii=False, indent=2))
                return 0
            if (
                record
                and record.get("choice") != "不需要"
                and record.get("formats")
                and (qa.delegated(record.get("choice")) or record.get("choice") in METHODS or record.get("mechanism") in METHODS)
            ):
                if not args.layout or not args.session:
                    p.error("工程导出需要同版布局文件及 PCB 会话")
                verify_project(state, review, record, read_json(args.layout), args.session)
    out = build(review, record, parent)
    if not args.example and (review.get("handoff") or {}).get("S12"):
        out["s12_id"] = review["handoff"]["S12"]["id"]
    if not args.example and (out["complete"] or out["status"] == "已跳过"):
        from workflow import persist
        updated = dict(state, enclosure=out)
        if state.get("enclosure") != out:
            updated["release"] = {"status": "外壳选择已变化，待重新发布", "files": []}
            for field in ("release_selection", "closeout", "final_commit_ref", "project_baseline_commit"):
                updated.pop(field, None)
        persist(ROOT, state, updated)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if not record or out["complete"] or out["status"] == "已跳过" else 2


def verify_project(state, review, r, layout, session):
    from m06 import fingerprint
    from m06_geometry import polygon
    from m08_eda import snapshot

    s = state["routing"]["handoff"]["M08"]
    model = r["model"]
    board = polygon(s["keepouts"]["outline"])
    if (
        layout["data_kind"] != "project"
        or layout["pcb_uuid"] != review["pcb_uuid"]
        or fingerprint(layout, state["pcb_preflight"], board) != s["layout_digest"]
        or not polygon(model["outline"]).equals(board)
        or model["pcb_mm"] != s["process"]["thickness_mm"]
        or set(model["parts"]) != set(layout["parts"])
    ):
        raise ValueError("外壳几何与原生板布局版本不符")
    for ref, part in model["parts"].items():
        p = layout["parts"][ref]
        if (
            not polygon(part["body"]).equals(polygon(p["body"]))
            or part["height_mm"] != p["height_mm"]
            or part["side"] != p["side"]
            or p["role"] in ("connector", "led", "button")
            and part["role"] != p["role"]
            or p.get("heat_source")
            and not part.get("hot")
        ):
            raise ValueError(ref + " 与同版布局不符")
    for h in model["mounts"]:
        if not any(
            h["xy"] == m["center"] and h["diameter_mm"] == m["diameter_mm"] for m in layout["holes"]
        ):
            raise ValueError("安装支柱与板孔不符")
    snap = snapshot("lceda-pro", session, s)
    if (
        snap["sha256"] != state["finishing"]["handoff"]["M09"]["readback_sha256"]
        or snap["data"]["violations"]
    ):
        raise ValueError("PCB 已变化，需复查 M08/M09")


if __name__ == "__main__":
    try:
        from m13_runtime import write_session
        with write_session():
            sys.exit(main())
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        IndexError,
        ImportError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"M10 输入、建模或接口异常：{exc}", file=sys.stderr)
        sys.exit(1)
