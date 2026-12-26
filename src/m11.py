"""M11 按选项发布同一版工程文件。"""

import interactions as qa
import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from m02 import ROOT, read_json
from m10 import digest, eligible, file_digest
from m11_exports import METHODS, checked_data, native_file

OPTIONS = {
    "bom": "BOM表",
    "gerber": "Gerber（含钻孔）",
    "position": "坐标文件",
    "assembly_map": "交互装配核对图（需同时勾选 BOM 与坐标）",
    "shell": "3D打印文件",
    "impedance": "阻抗控制表",
    "report": "交付报告",
    "assembly": "装配图",
}
CASE = ROOT / "tests/case-11-m11-release"
STATE = ROOT / ".eda-master/state.json"
TOPIC = "#嘉立创EDA AI生态热身赛"


def choose(other, state):
    from dft import LABEL
    ready = ((state.get("finishing") or {}).get("handoff") or {}).get("M11", {}).get("probes")
    options = {**OPTIONS, **({"dft": LABEL} if ready and state.get("rigor_level") in ("L2","L3") else {})}
    import tkinter as tk
    from tkinter import ttk

    win = tk.Tk()
    win.title("📦 请勾选导出文件")
    selected = {}
    answer = None
    for key, title in {**options, **other}.items():
        selected[key] = tk.BooleanVar(value=False)
        ttk.Checkbutton(win, text=title, variable=selected[key]).pack(
            anchor="w", padx=16
        )

    def toggle(value):
        for var in selected.values():
            var.set(value)
        detail.delete(0, tk.END)

    ttk.Label(win, text="其它（填写输入记录 other 中的名称）").pack(anchor="w", padx=16)
    detail = ttk.Entry(win)
    detail.pack(fill="x", padx=16)

    def confirm():
        nonlocal answer
        from tkinter import messagebox

        extra = detail.get().strip()
        if extra:
            key = next((k for k, label in other.items() if extra in (k, label)), None)
            if key is None:
                messagebox.showinfo(
                    "其它交付物", "请先在输入记录 other 中登记该文件、版本及 SHA-256"
                )
                return
            selected[key].set(True)
        if selected["assembly_map"].get() and not (selected["bom"].get() and selected["position"].get()):
            messagebox.showwarning("装配核对", "请同时勾选 BOM 和坐标文件，或取消装配核对图。",parent=win)
            return
        answer = [key for key, var in selected.items() if var.get()]
        win.destroy()

    def delegate():
        # 只保留用户已经明确勾选的项目。
        qa.resolve("随便", "沿用已勾选项", "未选的文件不会额外导出")
        confirm()

    ttk.Label(win, text=qa.WARNING+" 仅保留已勾选项。", wraplength=315).pack(padx=16,pady=4)
    for title, action in [
        ("全选", lambda: toggle(True)),
        ("都不需要", lambda: toggle(False)),
        ("随便（我不知道 / 我不清楚）", delegate),
        ("确认", confirm),
    ]:
        ttk.Button(win, text=title, command=action).pack(fill="x", padx=12, pady=2)
    win.mainloop()
    return answer


def lineage(s):
    return digest(
        {
            k: s.get(k)
            for k in (
                *(("s1", "safety_scope") if s.get("s1") else ()),
                *(("s2", "emc_scope") if s.get("s2") else ()),
                *(("s7_product", "product_scope") if s.get("s7_product") or s.get("product_scope") else ()),
                "requirements_baseline",
                "rigor_level",
                "selection",
                "schematic",
                "pcb_preflight",
                "layout",
                "routing",
                "finishing",
                "drc_review",
                "enclosure",
            )
        }
    )


def fixture():
    def result(number):
        return read_json(
            next((ROOT / "tests").glob(f"case-{number:02}-*/实际输出/结果.json"))
        )["fixture"]

    return {
        "drc_review": result(9),
        "finishing": result(8),
        "enclosure": result(10),
        "rigor_level": "L2",
    }


def gate(state, record, kind):
    f, r = state["finishing"], state["drc_review"]
    from m09_scope import complete
    if not eligible(r) or not complete(r,state["rigor_level"]) or f.get("review_ready") is not True or f.get("issues"):
        raise ValueError("等待 M08、M09 完成并清零")
    m = f["handoff"]["M09"]
    if (
        any(x["data_kind"] != kind for x in (r, f, record))
        or len(
            {
                r["finish_digest"],
                f["finish_digest"],
                m["finish_digest"],
                f["handoff"]["M11"]["finish_digest"],
                record["finish_digest"],
            }
        )
        != 1
        or not r["pcb_uuid"] == m["pcb_uuid"] == record["pcb_uuid"]
        or m["rigor_level"] != state["rigor_level"]
        or record["revision"] != f["revision"]
    ):
        raise ValueError("M08、M09、交付输入版本不一致")
    if not re.fullmatch(r"v\d+\.\d+", record["version"]):
        raise ValueError("发布版本须为 vX.Y")
    return f["handoff"]["M11"]


def rows(value, required):
    return bool(
        isinstance(value, list)
        and value
        and all(
            isinstance(row, dict)
            and all(isinstance(row.get(k), str) and row[k].strip() for k in required)
            for row in value
        )
    )


def evidence(record, level, production):
    if not rows(record["trace"], ("req", "device", "pcb", "evidence")) or not rows(
        record["changes"], ("revision", "change")
    ):
        raise ValueError("缺少需求追溯或变更记录")
    if record["revision"] not in {change["revision"] for change in record["changes"]}:
        raise ValueError("变更日志未覆盖本次修订")
    process = record["process"]
    if process["finish"] not in (
        "HASL",
        "OSP",
        "ENIG",
        "ImAg",
        "ImSn",
        "HardGold",
    ) or not process.get("special"):
        raise ValueError("表面处理或特殊工艺未声明")
    for flag in ("fine_pitch", "export", "lead_free", "microstrip"):
        if not isinstance(process.get(flag), bool):
            raise TypeError("工艺条件未确认")
    if (
        process["fine_pitch"]
        and process["finish"] == "HASL"
        or process["export"]
        and not process["lead_free"]
    ):
        raise ValueError("细间距或出口无铅工艺不符")
    notes = []
    if process["microstrip"] and process["finish"] != "ENIG":
        notes.append("微带阻抗板优先沉金，请复核所选表面处理")
    if level != "L1":
        contract = record["firmware_contract"]
        if not (
            rows(contract["boot_pins"], ("pin", "level"))
            and rows(contract["debug"], ("pin", "signal"))
            and isinstance(contract["version_readout"], str)
            and contract["version_readout"].strip()
            and rows(contract["compatibility"], ("hardware", "firmware"))
            and any(
                row["hardware"] == record["version"]
                for row in contract["compatibility"]
            )
        ):
            raise ValueError("硬件固件接口契约不全或版本不匹配")
        readiness = record.get("factory", {})
        ready = all(
            isinstance(readiness.get(k), str) and readiness[k].strip()
            for k in ("pcb", "assembly")
        )
        if level == "L3" and (
            not ready
            or not rows(
                record["icd"], ("connector", "protocol", "mechanical", "revision")
            )
        ):
            raise ValueError("L3 缺少厂方准备度或受控 ICD")
        if not ready:
            notes.append("L2 提示：核对板厂与装配厂准备度")
    return {
        "process": process,
        "fabrication": production["fabrication"],
        "stack": production["stack"],
        "impedance": production["impedance"],
        "notes": notes,
    }


def checked_source(root, item):
    path = (ROOT / item["path"]).resolve()
    if (
        not path.is_relative_to(root.resolve())
        or not path.is_file()
        or file_digest(path) != item["sha256"]
    ):
        raise ValueError("源文件越界、丢失或 SHA-256 已变化")
    return path.read_bytes()


def fetch_native(session, uuid, key, record, capture):
    manual = record.get("manual") or {}
    if key == "bom" and "gerber" in record["selections"] and manual.get("enabled") is not False:
        return native_file(session, uuid, key, record, capture=capture)
    return native_file(session, uuid, key, record)


def inventory_lines(state):
    rows=((state.get("selection") or {}).get("card") or {}).get("inventory",[])
    lines=["","## 库存与 MOQ","", "数据为 M02 选型时快照，投产前需复查。"]
    if not rows:
        return lines+["缺少可追溯的选型快照，待复核。"]
    lines+=["","| 料号 | 生命周期 | 库存 | MOQ | 查询时间 | 核对 |","|---|---|---:|---:|---|---|"]
    for row in rows:
        cells=[row.get(k) for k in ("code","lifecycle","stock","moq","queried_at","scan")]
        lines.append("| "+" | ".join(str(x if x is not None else "待核对").replace("|","／").replace("\n"," ").replace("\r"," ") for x in cells)+" |")
    return lines


def receipt_for(manifest):
    if not manifest.get("folder"):
        return manifest
    keys = ("folder", "tag", "timestamp", "version", "files", "design_digest", "handoff", "video")
    receipt = {k: manifest[k] for k in keys}
    if "M18" in manifest:
        receipt["M18"] = manifest["M18"]
    receipt.update(status="已导出", manifest_sha256=file_digest(ROOT / manifest["folder"] / "Manifest.json"))
    return receipt


def check_receipt(root, receipt, state):
    base = (root / "exports/release").resolve()
    folder = (root / receipt["folder"]).resolve()
    index = folder / "Manifest.json"
    if (not base.is_relative_to(root.resolve()) or not folder.is_relative_to(base)
            or index.is_symlink() or file_digest(index) != receipt["manifest_sha256"]):
        raise ValueError("M11 清单位置或校验值不符")
    manifest = read_json(index)
    verify(folder, manifest, state)
    if (manifest["data_kind"] != "project" or manifest.get("M18") != receipt.get("M18")
            or any(manifest[k] != receipt[k] for k in
                   ("folder", "tag", "timestamp", "version", "files", "design_digest", "handoff", "video"))):
        raise ValueError("M11 登记与发布包不符")
    return manifest


def verify(folder, manifest, state, *, expected=None):
    rows = manifest["files"]
    if (not rows or len({row["name"].casefold() for row in rows}) != len(rows)
            or manifest["pcb_uuid"] != state["drc_review"]["pcb_uuid"]
            or manifest["data_kind"] != state["drc_review"]["data_kind"]
            or manifest["tag"] != manifest["version"] + "-M11"):
        raise ValueError("发布包为空、文件重名或工程身份不符")
    for row in rows:
        name = row["name"]
        path = folder / name
        if (not name or name.casefold() == "manifest.json" or any(c in name for c in "/\\:")
                or path.is_symlink() or not path.is_file() or path.resolve().parent != folder.resolve()
                or type(row.get("bytes")) is not int or path.stat().st_size != row["bytes"]):
            raise ValueError("非法交付路径或文件长度变化")
    manual = manifest.get("M18", {})
    docs = manual.get("files", [])
    if "M18" in manifest:
        if not {"bom","gerber"} <= set(manifest["selections"]):
            raise ValueError("M18 缺少同批制造资料")
        if manual.get("status") == "跳过":
            if docs or not manual.get("reason"):
                raise ValueError("M18 跳过记录不完整")
        elif (manual.get("status") not in ("双版本", "离线版") or not docs
              or not docs[0].endswith(".html") or docs not in ([docs[0]], [docs[0], docs[0][:-5]+".pdf"])):
            raise ValueError("M18 主文件缺失或附件不匹配")
    if {r["name"] for r in rows if "-元件功能手册-" in r["name"]} != set(docs):
        raise ValueError("M18 附件登记不一致")
    from s13 import guard as check_transfer
    if check_transfer(state) != manifest.get("S13"):
        raise ValueError("S13 回归与交付记录不符")
    from s12 import release as variant_release
    variant = variant_release(state)
    manual_names=set(manifest.get("M18",{}).get("files",[]))
    if manual_names:
        if not {"bom","gerber"}<=set(manifest["selections"]) or not manual_names <= {f["name"] for f in manifest["files"]} or any(
            not re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]+-元件功能手册-'+re.escape(manifest["version"])+r"\.(html|pdf)",n)
            for n in manual_names):
            raise ValueError("M18 交付物与发布清单不符")
    if variant != manifest.get("S12") or variant and (
        manifest["version"] != variant["version"] or any(
            row["name"] not in manual_names and not row["name"].startswith(variant["variant"]+"_"+variant["version"]+"_") for row in manifest["files"])):
        raise ValueError("S12 发布文件与变体不一致")
    if manifest["data_kind"] == "project":
        from s10 import guard as margin_guard
        if manifest["production"].get("S10") != margin_guard(state):
            raise ValueError("S10 审查与交付记录不一致")
        from s1 import verify_release
        verify_release(state, manifest)
        from s2 import release as emc_release
        if manifest.get("S2") != emc_release(state):
            raise ValueError("S2 发布复核已过期")
        from s7 import release as security_release
        if manifest.get("S7") != security_release(state, manifest["version"], manifest.get("firmware_contract")):
            raise ValueError("S7 产品安全复核已过期")
    if manifest["design_digest"] != lineage(state):
        raise ValueError("设计已变更，旧产物失效，须重导")
    disk = read_json(folder / "Manifest.json")
    if disk != manifest or {p.name for p in folder.iterdir()} != {
        "Manifest.json",
        *(f["name"] for f in manifest["files"]),
    }:
        raise ValueError("发布清单或目录已变化")
    for item in manifest["files"]:
        if (
            Path(item["name"]).name != item["name"]
            or file_digest(folder / item["name"]) != item["sha256"]
            or item["version"] != manifest["version"]
            or item["timestamp"] != manifest["timestamp"]
        ):
            raise ValueError("发布文件被改动或混版")
    from assembly import verify_map
    selected = manifest["selections"]
    if not isinstance(selected, list) or len(selected) != len(set(selected)):
        raise ValueError("交付选项重复或格式错误")
    prefix = manifest["version"] + "_" + datetime.fromisoformat(manifest["timestamp"]).strftime("%Y%m%dT%H%M%SZ") + "_"
    if variant:
        prefix = variant["variant"] + "_" + prefix
    names = {item["name"] for item in rows}
    for key, (_, _, suffix) in METHODS.items():
        name = prefix + suffix
        if (key in selected) != (name in names):
            raise ValueError("交付选择与实际文件不一致 " + key)
        if key in selected:
            raw = (folder / name).read_bytes()
            if expected is not None and raw != expected.get(key):
                raise ValueError("缓存文件与本次导出数据不一致 " + key)
            if raw != checked_data(key, raw):
                raise ValueError("制造文件格式发生变化 " + key)
    verify_map(folder, manifest, prefix)
    import dft
    dft.verify(folder, names, prefix, selected, state)


def jsonfile(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )


def publish(state, record, parent, kind, fetch, recheck, stamp=None, *, capture=None, ask_manual=None, model=None):
    if "manual" in record and (not isinstance(record["manual"],dict)
            or type(record["manual"].get("enabled",False)) is not bool):
        raise ValueError("M18 选择须明确为布尔值")
    selection = record["selections"]
    extras = record.get("other", {})
    if (
        not isinstance(selection, list)
        or not isinstance(extras, dict)
        or set(extras) & (OPTIONS.keys() | {"dft"})
        or len(selection) != len(set(selection))
        or set(selection) - OPTIONS.keys() - {"dft"} - extras.keys()
    ):
        raise ValueError("导出选择无效")
    if "assembly_map" in selection and not {"bom","position"} <= set(selection):
        raise ValueError("装配核对图仅在同时选择 BOM 和坐标文件时可用")
    from s1 import guard
    from s10 import guard as margin_guard
    margin = margin_guard(state) if kind == "project" else None
    safety = guard(state, 11, record) if kind == "project" else None
    from s2 import release as emc_release
    emc = emc_release(state) if kind == "project" else None
    handoff = gate(state, record, kind)
    from s12 import release as variant_release
    variant = variant_release(state,record)
    from s13 import guard as check_transfer
    transfer = check_transfer(state)
    if transfer and transfer["version"] != record["version"]:
        raise ValueError("S13 目标版与发布版本不符")
    if not selection:
        return {"status": "未选任何产物", "files": [], "handoff": "M12", "design_digest": lineage(state)}
    version = record["version"]
    from s7 import release as security_release
    security = security_release(state, version, record.get("firmware_contract")) if kind == "project" else None
    case_record = Path(record["case_record"])
    if (
        not (ROOT / case_record).resolve().is_relative_to((ROOT / "tests").resolve())
        or not (ROOT / case_record).is_file()
        or case_record.is_absolute()
        or ".." in case_record.parts
    ):
        raise ValueError("验收案例记录须在仓库 tests 下")
    level = state["rigor_level"]
    context = evidence(record, level, handoff["production"])
    if margin:
        context["S10"] = margin
    from s8 import release as supply_release
    supply = supply_release(state, record)
    if supply:
        context["S8"] = supply
    topics = (state.get("pcb_preflight") or {}).get("handoff", {}).get("M07", {}).get("S6")
    if topics:
        summary = state["drc_review"]["handoff"].get("S6", {})
        if summary.get("plan") != topics or state["finishing"]["dfm"].get("S6") != summary:
            raise ValueError("S6 专题计划或 M08/M09 结果不一致")
        context["S6"] = summary
    flex = (state.get("pcb_preflight") or {}).get("handoff", {}).get("M07", {}).get("S5")
    if flex:
        from s5 import verification
        if state["drc_review"]["handoff"].get("S5") != flex:
            raise ValueError("S5 与 M09 复核版本不一致")
        context["S5"] = {"plan": flex, "tests": verification(record)}
    if (state.get("pcb_preflight") or {}).get("handoff", {}).get("M07", {}).get("S3"):
        from s3 import manufacture
        context["bga_fill"] = manufacture(state, record)
    if kind == "project":
        schematic = state["schematic"]
        covered = {row["req"] for row in record["trace"]}
        parts = schematic["handoff"]["packages"]
        if covered != set(schematic["req_coverage"]) or any(
            row["device"] not in parts for row in record["trace"]
        ):
            raise ValueError("需求追溯与同版原理图的 REQ 或位号不符")
    recheck()
    # 先完成两份制造数据的获取和校验再询问。把回答纳入发布标识，防止复用不同选择的旧包。
    cached, native_batch = {}, {}

    def obtain(key):
        if key not in cached:
            raw = fetch(key)
            cached[key] = checked_data(key, raw)
            # 原有固定样本把输入摘要写在 record 内，同一字节无需重复登记。
            declared = (record.get("native_files") or {}).get(key, {}).get("sha256")
            if kind != "fixture" or declared != hashlib.sha256(raw).hexdigest():
                native_batch[key] = hashlib.sha256(cached[key]).hexdigest()
        return cached[key]

    if {"bom","gerber"} <= set(selection) and ask_manual and "enabled" not in (record.get("manual") or {}):
        for item in ("bom","gerber"):
            obtain(item)
        if ask_manual():
            record=dict(record,manual=dict(record.get("manual") or {},enabled=True))
    fingerprint = lineage(state)
    identity = {"record": record, "design": fingerprint, "schema": 1}
    if {"bom","gerber"} <= set(selection) and (record.get("manual") or {}).get("enabled") is True:
        # 对同版网表暂时不可用后恢复的情形，允许重试，不复用已跳过手册的旧包。
        for key in ("bom", "gerber"):
            obtain(key)
        if capture is not None:
            identity["manual_batch"] = [digest(capture), *(hashlib.sha256(cached[k]).hexdigest()
                                                          for k in ("bom","gerber"))]
    if {"bom","position"} <= set(selection):
        identity["pair_check"] = 1
        for key in ("bom","position"):
            obtain(key)
        identity["assembly_batch"]=[hashlib.sha256(cached[k]).hexdigest() for k in ("bom","position")]
    for key in METHODS:
        if key in selection:
            obtain(key)
    if native_batch:
        identity["native_batch"] = native_batch
    release_id = digest(identity)
    folder = parent / (version + "-" + release_id[:12])
    if variant:
        folder = parent / variant["variant"] / folder.name
        if not folder.resolve().is_relative_to(parent.resolve()):
            raise ValueError("S12 变体目录越界")
        folder.parent.mkdir(parents=True,exist_ok=True)
    parent.mkdir(parents=True, exist_ok=True)
    if folder.exists():
        old = read_json(folder / "Manifest.json")
        receipt = state.get("release", {})
        if receipt.get("folder") == folder.relative_to(ROOT).as_posix() and receipt.get(
            "manifest_sha256"
        ) != file_digest(folder / "Manifest.json"):
            raise ValueError("已登记的发布清单发生变化")
        if old["release_id"] != release_id:
            raise ValueError("发布记录不一致")
        if old.get("selections") != selection:
            raise ValueError("缓存包与本次勾选不一致")
        verify(folder, old, state, expected=cached)
        for key in selection:
            if key in extras:
                checked_source(
                    CASE if kind == "fixture" else ROOT / "projects", extras[key]
                )
            elif key == "shell":
                for item in state["enclosure"]["files"]:
                    checked_source(
                        CASE.parent / "case-10-m10-enclosure"
                        if kind == "fixture"
                        else ROOT / "exports/enclosure",
                        item,
                    )
        recheck()
        return old
    timestamp = stamp or datetime.now(UTC).replace(microsecond=0).isoformat()
    stamp_dt = datetime.fromisoformat(timestamp)
    prefix = version + "_" + stamp_dt.strftime("%Y%m%dT%H%M%SZ") + "_"
    if variant:
        prefix = variant["variant"]+"_"+prefix
    with TemporaryDirectory(dir=parent) as tmp:
        staging = Path(tmp) / "package"
        staging.mkdir()

        def write(name, data):
            if (
                not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", name)
                or (staging / (prefix + name)).exists()
            ):
                raise ValueError("产物名称重复或含非英文字符")
            (staging / (prefix + name)).write_bytes(data)

        def document(name, value):
            write(
                name, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
            )

        bom_data=None
        for key in selection:
            if key in METHODS:
                data = cached[key]
                write(METHODS[key][2], data)
                if key=="bom":
                    bom_data=data
            elif key == "dft":
                import dft
                for name, data in dft.files(state).items():
                    write(name, data)
            elif key == "impedance":
                document("Impedance.json", handoff["production"])
            elif key == "shell":
                enc = state["enclosure"]
                if not (
                    enc["complete"]
                    and enc["data_kind"] == kind
                    and enc["pcb_uuid"] == record["pcb_uuid"]
                    and enc["finish_digest"] == record["finish_digest"]
                    and enc["files"]
                ):
                    raise ValueError("缺少同版 M10 外壳交付")
                for item in enc["files"]:
                    write(
                        item["name"],
                        checked_source(
                            CASE.parent / "case-10-m10-enclosure"
                            if kind == "fixture"
                            else ROOT / "exports/enclosure",
                            item,
                        ),
                    )
            elif key in extras:
                item = extras[key]
                if (
                    item["revision"] != record["revision"]
                    or item["finish_digest"] != record["finish_digest"]
                ):
                    raise ValueError("其它文件版本不符")
                write(
                    item["name"],
                    checked_source(
                        CASE if kind == "fixture" else ROOT / "projects", item
                    ),
                )
        # 随附件包含在用户确认的发布清单中；此处保留各自的结构化字段。
        manifest = {
            "data_kind": kind,
            "version": version,
            "tag": version + "-M11",
            "revision": record["revision"],
            "timestamp": timestamp,
            "pcb_uuid": record["pcb_uuid"],
            "release_id": release_id,
            "design_digest": fingerprint,
            "selections": selection,
            "production": context,
            "panel": handoff["panel"],
            "trace": record["trace"],
            "changes": record["changes"],
            "factory": record.get("factory"),
            "video": "docs/视频脚本.md",
            "case_record": case_record.as_posix(),
            "folder": folder.relative_to(ROOT).as_posix(),
            "handoff": "M12",
        }
        if variant:
            manifest["S12"] = variant
        if transfer:
            manifest["S13"] = transfer
        if safety:
            manifest["S1"] = safety
        if emc:
            manifest["S2"] = emc
        if security:
            manifest["S7"] = security
        if level != "L1" or record.get("firmware_contract"):
            manifest["firmware_contract"] = record["firmware_contract"]
        if level == "L3":
            manifest["icd"] = record["icd"]
        if {"bom","gerber"} <= set(selection):
            import m18
            opts=record.get("manual") or {}
            if opts.get("enabled") is True:
                captured=capture or {}
                sch=(state.get("schematic") or {}).get("handoff") or {}
                if captured.get("reason") or not captured.get("netlist"):
                    manifest["M18"]={"status":"跳过","reason":captured.get("reason") or "未取得与 BOM 同批的网表"}
                else:
                    settings=dict(opts)
                    if sch.get("manual_pages"):
                        settings["pages"]=sch["manual_pages"]
                    name=record.get("project") or sch.get("manual_project") or state.get("project_name")
                    manifest["M18"]=m18.export(staging,name,version,bom_data,captured["netlist"],
                                               settings,stamp=timestamp+(" · 合成案例" if kind=="fixture" else ""),model=model)
        if {"bom", "position"} <= set(selection):
            from assembly import map_title, read_pair, review
            snapshot = read_pair(cached["bom"], cached["position"])
            checks = review(snapshot)
            manifest["assembly_review"] = checks
            if "assembly_map" in selection:
                from assembly_view import render
                write("AssemblyMap.html", render(snapshot, checks, map_title(manifest)))
                manifest["assembly_map"] = {"prefix": prefix, "report": checks}
        if "report" in selection:
            names = sorted(
                [p.name for p in staging.iterdir()]
                + [prefix + "Report.md", "Manifest.json"]
            )
            lines = [
                f"# {version} 交付报告",
                "",
                "数据来源：" + kind,
                *(inventory_lines(state) if kind=="project" else []),
                *(["", "## BOM 与坐标核对", "",
                   f"共 {checks['count']} 个位号，{len(checks['pending'])} 个待复核。详见清单 assembly_review。",
                   checks["scope"]] if "assembly_review" in manifest else []),
                *(["", "## S8 厂方准备度 · " + supply["phase"],
                   *[name + " · " + " / ".join(info[k] for k in
                     ("capability", "certification", "capacity", "lead_time", "ref"))
                     for name, info in (("板厂", supply["audit"]["factories"]["pcb"]),
                                        ("装配厂", supply["audit"]["factories"]["assembly"]))],
                   "首件记录核对通过" if supply["production_ready"] else "仅限试产，尚未放行量产"]
                  if supply else []),
                "",
                "文件 | 工程版本 | 统一时间",
                "--- | --- | ---",
                *[f"{name} | {version} | {timestamp}" for name in names],
                "",
                "## 工艺、追溯、变更与分级附件",
                "",
                "```json",
                json.dumps(manifest, ensure_ascii=False, indent=2),
                "```",
            ]
            write("Report.md", ("\n".join(lines) + "\n").encode())
        manifest["files"] = [
            {
                "name": p.name,
                "bytes": p.stat().st_size,
                "sha256": file_digest(p),
                "timestamp": timestamp,
                "version": version,
            }
            for p in sorted(staging.iterdir())
        ]
        jsonfile(staging / "Manifest.json", manifest)
        recheck()
        verify(staging, manifest, state)
        staging.rename(folder)
    return manifest


def save_state(old, new):
    if digest(old) != digest(read_json(STATE)):
        raise ValueError("并发状态变化，请重读工程")
    if new.get("release") != old.get("release"):
        for key in ("closeout", "final_commit_ref", "project_baseline_commit"):
            new.pop(key, None)
    prior = old.get("module_results", {}).get("M16")
    receipt = new.get("release") or {}
    if prior and receipt.get("manifest_sha256") != (old.get("release") or {}).get("manifest_sha256"):
        if receipt.get("status") == "已导出":
            from m16 import sync
            path = (ROOT / receipt["folder"] / "Manifest.json").resolve()
            if not path.is_relative_to((ROOT / "exports/release").resolve()) or file_digest(path) != receipt["manifest_sha256"]:
                raise ValueError("M11 清单来源不符")
            sync(new, read_json(path))
        else:
            new["module_results"] = {**new["module_results"], "M16": dict(prior, complete=False)}
    from workflow import persist
    persist(ROOT, old, new)


def live(state, session, sch_session):
    from m08_eda import snapshot
    from m11_source import sources

    review = state["drc_review"]
    if state["schematic"]["handoff"].get("S11"):
        from m05_eda import readback
        from s11_rules import verify
        uuid = review["pcb_uuid"]
        verify(state["schematic"], uuid, state["pcb_preflight"]["handoff"].get("S11"),
               readback("lceda-pro", session, uuid))
    sealed = (review.get("handoff") or {}).get("M11")
    if not sealed or not session or not sch_session:
        raise ValueError("请提供原理图及 PCB 会话，并重新运行 M09 取得当前版文档指纹")
    snap = snapshot("lceda-pro", session, state["routing"]["handoff"]["M08"])
    current = sources(
        "lceda-pro", session, sch_session, review["pcb_uuid"], sealed["pages"]
    )
    if (
        current != sealed["sources"]
        or snap["data"]["violations"]
        or snap["sha256"] != state["finishing"]["handoff"]["M09"]["readback_sha256"]
    ):
        raise ValueError("原生工程已变化，旧产物失效，需重新清零并导出")


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("record", type=Path, nargs="?")
    p.add_argument("--example", action="store_true")
    p.add_argument("--panel", action="store_true")
    p.add_argument("--manual", action=argparse.BooleanOptionalAction, default=None,
                   help="已确认在 BOM 与 Gerber 导出后附加元件功能手册，默认否")
    p.add_argument("--check", action="store_true")
    p.add_argument("--publish", action="store_true")
    p.add_argument("--session")
    p.add_argument("--schematic-session")
    args = p.parse_args()
    state = fixture() if args.example else read_json(STATE)
    kind = "fixture" if args.example else "project"
    parent = CASE / "实际输出" if args.example else ROOT / "exports/release"
    if args.example and args.publish:
        p.error("案例模式仅生成测试产物")

    def recheck():
        if not args.example:
            if lineage(read_json(STATE)) != lineage(state):
                raise ValueError("设计已变更，旧产物失效")
            live(state, args.session, args.schematic_session)

    if args.check or args.publish:
        if args.example:
            record = read_json(args.record or CASE / "request.json")
            if args.manual is not None:
                record["manual"]=dict(record.get("manual") or {},enabled=args.manual)
            identity = {"record": record, "design": lineage(state), "schema": 1}
            if {"bom","position"} <= set(record["selections"]):
                identity["pair_check"] = 1
                identity["assembly_batch"] = [
                    hashlib.sha256(checked_data(k,checked_source(CASE,record["native_files"][k]))).hexdigest()
                    for k in ("bom","position")]
            token = digest(identity)
            folder = parent / (record["version"] + "-" + token[:12])
            manifest = read_json(folder / "Manifest.json")
        else:
            receipt = state.get("release", {})
            if receipt.get("status") != "已导出":
                raise ValueError("当前没有可发布的有效交付包")
        try:
            if args.example:
                verify(folder, manifest, state)
            else:
                manifest = check_receipt(ROOT, receipt, state)
            recheck()
        except (ValueError, OSError, KeyError, TypeError):
            if not args.example:
                save_state(
                    state, dict(state, release=dict(receipt, status="待重新核验"))
                )
            raise
        if args.publish:
            from m11_git import deliver

            print(
                json.dumps(
                    deliver(state, manifest, save_state, recheck), ensure_ascii=False
                )
            )
        else:
            print("文件、版本与时间核验通过")
        return
    if not args.record and not args.example:
        review = state["drc_review"]
        if not eligible(review):
            print("等待实际工程 M09 清零")
            return
        from s10 import guard as margin_guard
        margin_guard(state)
        from s12 import release as variant_release
        variant = variant_release(state)
        selected = [] if qa.mode.active() and not args.panel else choose({}, state)
        if selected is not None:
            choice = {
                **({"s12_id":variant["id"]} if variant else {}),
                "selections": selected,
                "finish_digest": review["finish_digest"],
                "pcb_uuid": review["pcb_uuid"],
            }
            updated = dict(state, release_selection=choice)
            if not selected:
                updated["release"] = {
                    "status": "未选任何产物",
                    "design_digest": lineage(state),
                    "files": [],
                    "handoff": "M12",
                }
            save_state(state, updated)
            if not selected:
                from postflight import offer
                choice = dict(choice,postflight=offer(updated,args.session,args.schematic_session))
            print(json.dumps(choice, ensure_ascii=False))
        return
    record = read_json(args.record or CASE / "request.json")
    if args.manual is not None:
        record["manual"]=dict(record.get("manual") or {},enabled=args.manual)
    gate(state, record, kind)
    if not args.example and "selections" not in record:
        saved = state.get("release_selection", {})
        if saved.get("s12_id")==record.get("s12_id") and (saved.get("finish_digest"), saved.get("pcb_uuid")) == (
            record["finish_digest"],
            record["pcb_uuid"],
        ):
            record["selections"] = saved["selections"]
    if not args.example and qa.mode.active():
        record.setdefault("selections", [])
    use_panel = args.panel or "selections" not in record
    if use_panel:
        selected = choose(
            {k: v.get("label", k) for k, v in record.get("other", {}).items()}, state
        )
        if selected is None:
            print("已取消")
            return
        record["selections"] = selected

    capture={}
    def fetch(key):
        if args.example:
            item = record["native_files"][key]
            if (
                item["revision"] != record["revision"]
                or item["finish_digest"] != record["finish_digest"]
            ):
                raise ValueError("模拟导出来源混版")
            return checked_source(CASE, item)
        return fetch_native(args.session, record["pcb_uuid"], key, record, capture)

    from m18 import ask

    out = publish(
        state,
        record,
        parent,
        kind,
        fetch,
        recheck,
        record.get("fixture_timestamp") if args.example else None,
        capture=None if args.example else capture,ask_manual=None if args.example else lambda: ask(use_panel),
    )
    if not args.example:
        receipt = receipt_for(out)
        from s8 import remember
        updated = dict(state, release=receipt)
        remember(updated, out)
        save_state(state, updated)
        from postflight import offer
        out = dict(out,postflight=offer(updated,args.session,args.schematic_session))
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        from m13_runtime import write_session
        with write_session():
            main()
    except (
        KeyError,
        IndexError,
        ValueError,
        TypeError,
        OSError,
        RuntimeError,
        BadZipFile,
        csv.Error,
        subprocess.SubprocessError,
    ) as exc:
        print("M11：" + str(exc), file=sys.stderr)
        sys.exit(1)
