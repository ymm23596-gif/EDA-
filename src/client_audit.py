"""在工作目录内的独立样板副本上运行原生只读检查。只打印计数与核对状态。"""

import argparse
import json
import subprocess
import sys
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import m01
import m04_eda
import m05_eda
import m06_eda
import m07_eda
import m08_eda
import m09_eda
import m11_source
import native_checks as nc
from m13_runtime import write_session
from m18_facts import net_map
from parts_table import compare_pins
from review_copy import working_copy

CLIENT = "lceda-pro"
TREE = """
const p=eda.dmt_Project,id=(await p.getCurrentProjectInfo())?.uuid;
if (!id) return null;
const status=await p.getReadyState(id);
if(status==="failed") throw Error("工程加载失败");
if (status!=="ready" || !await p.waitForReady(id,2000)) return {pending:id};
const pages=await eda.dmt_Schematic.getAllSchematicPagesInfo();
const boards=await eda.dmt_Pcb.getAllPcbsInfo();
if (!pages?.length || !boards?.length) return {pending:id};
if ((await p.getCurrentProjectInfo())?.uuid!==id) throw Error("工程切换");
return {id, pages:pages.map(({uuid,name,parentSchematicUuid})=>({uuid,name,parentSchematicUuid})),
 boards:boards.map(({uuid,parentProjectUuid})=>({uuid,parentProjectUuid}))};
"""
OPEN = """
const {id,uuid}=__CLI__.args,c=eda.dmt_EditorControl;
if((await eda.dmt_Project.getCurrentProjectInfo())?.uuid!==id) throw Error("工程切换");
const tab=await c.openDocument(uuid);
if(!tab || !await c.activateDocument(tab) || !await c.waitForDocumentReady(tab,20000)) throw Error("画布未就绪");
const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
return doc?.uuid===uuid && doc?.parentProjectUuid===id;
"""
NET = """
const u=__CLI__.args.uuid;
if ((await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid!==u) throw Error("目标板不符");
const result=await eda.pcb_Net.getNetlist("Protel2");
if ((await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid!==u) throw Error("切板");
return result;
"""


def cli(*args):
    return m01.query(CLIENT, *args)


def invoke(key, code, **args):
    return cli(
        "invoke",
        "--session",
        key,
        "--timeout",
        "25000",
        "--code",
        code,
        "--args",
        json.dumps(args),
    )


def active():
    rows = [s for s in cli("session", "list") if s.get("status") == "alive"]
    ids = {s["sessionId"]: s for s in rows}
    if len(ids) != len(rows) or not all(ids):
        raise ValueError("会话标识冲突")
    return ids


def bound(row, path):
    # 客户端和检查进程的工作目录可能不同，不能用本进程解释客户端相对路径。
    raw = row.get("path")
    return bool(raw) and Path(raw).is_absolute() and Path(raw).resolve() == path


@contextmanager
def isolated(path, *, offline=False):
    path = path.resolve(strict=True)
    if (
        path.suffix.lower() not in (".eprj2", ".eprj3")
        or not path.is_file()
        or not path.is_relative_to((m01.ROOT / ".local").resolve())
    ):
        raise ValueError("请提供工作仓库内的 .eprj2 或 .eprj3 测试副本")
    before = active()
    if any(r.get("path") and not Path(r["path"]).is_absolute() for r in before.values()):
        raise ValueError("现有会话使用相对路径，无法排除工程已打开")
    if any(bound(r, path) for r in before.values()):
        raise ValueError("此副本已有活动会话")
    mode = ("--mode", "offline") if offline else ()
    new = cli("open", "--path", str(path), "--headless", "true", *mode)
    key = new["sessionId"] if isinstance(new, dict) else new

    def owned():
        row = active().get(key, {})
        return (
            key not in before
            and row.get("origin") == "cli"
            and row.get("headless") is True
            and row.get("status") == "alive"
            and bound(row, path)
        )

    if not owned():
        raise ValueError("新窗口归属或路径不明，保留现场")
    try:
        yield key
    finally:
        if not owned():
            raise ValueError("窗口归属或路径变化，未自动关闭")
        cli("session", "close", "--session", key, "--destroy", "true")
        if key in active():
            raise ValueError("临时会话未关闭")


def tree(key):
    deadline = time.monotonic() + 180
    expected = None
    while time.monotonic() < deadline:
        value = invoke(key, TREE)
        if value:
            found = value.get("pending") or value.get("id")
            if expected and expected != found:
                raise ValueError("等待期间工程切换")
            expected = found
            if time.monotonic() >= deadline:
                break
        if value and value.get("pages") and value.get("boards"):
            if len(value["boards"]) != 1:
                raise ValueError("仅支持独立单板副本")
            board = value["boards"][0]
            pages = value["pages"]
            if (
                not value["id"]
                or not board["uuid"]
                or board["parentProjectUuid"] != value["id"]
                or len({p["parentSchematicUuid"] for p in pages}) != 1
                or not pages[0]["parentSchematicUuid"]
                or len({p["uuid"] for p in pages}) != len(pages)
            ):
                raise ValueError("仅核对同一工程的一份原理图与一块关联板")
            return value
        time.sleep(0.45)
    raise ValueError("等待工程树超时，未取得原理图和 PCB")


def pcb_snapshot(key):
    """只读对照所需的位号、锚点与引脚。不会输出原始设计。"""
    data = tree(key)
    uid = data["boards"][0]["uuid"]
    if invoke(key, OPEN, id=data["id"], uuid=uid) is not True:
        raise ValueError("活动 PCB 不符")
    positions = m06_eda.positions(CLIENT, key, uid)
    pins = net_map(
        m11_source.transfer(CLIENT, key, m11_source.net_source("pcb"), uuid=uid)
    )
    if tree(key) != data or pins.keys() - positions.keys():
        raise ValueError("工程树变化或存在未定位的网表位号")
    return positions, pins


def compare_boards(before, after):
    old, a = before
    new, b = after
    common = old.keys() & new.keys()
    diff = compare_pins(a, b)
    return {
        "refs_removed": len(old.keys() - new.keys()),
        "refs_added": len(new.keys() - old.keys()),
        "moved": sum(old[k][:2] != new[k][:2] for k in common),
        "layer_or_rotation": sum(old[k][2:] != new[k][2:] for k in common),
        "pins_removed": diff["schematic_only"],
        "pins_added": diff["pcb_only"],
        "net_changed": diff["net_mismatch"],
    }


RATS = """
const {uuid, cursor}=__CLI__.args, doc=eda.pcb_Document;
async function guard() {
  if ((await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid!==uuid) throw Error("目标板不符");
  if (await doc.getCalculatingRatlineStatus()!=="active") throw Error("飞线计算未启用");
}
await guard();
const page=await doc.getRatlines(cursor?{cursor}:{});
await guard();
return page;
"""


def document(key, uid):
    return m11_source.transfer(CLIENT, key, m11_source.SOURCE, uuid=uid, allowed=[uid])


def endpoint_summary(diff):
    return {
        "schematic_only": sum(c["after"] is None for c in diff),
        "pcb_only": sum(c["before"] is None for c in diff),
        "net_mismatch": sum(
            c["before"] is not None and c["after"] is not None for c in diff
        ),
    }


def collect(key, *, compare=False, reference=None):
    """取源、原生检查、再次核对文档源。返回摘要及仅在用户选择时保存的复核数据。"""
    data = tree(key)
    pages = data["pages"]
    uid = data["boards"][0]["uuid"]
    project = data["id"]

    def activate(uuid):
        if invoke(key, OPEN, id=project, uuid=uuid) is not True:
            raise ValueError("活动图页或所属工程不符")

    def source():
        return m11_source.sources(CLIENT, key, key, uid, pages)

    if not compare:
        activate(pages[0]["uuid"])
        baseline = source()
        erc = m04_eda.native_check(
            CLIENT, key, {"uuid": pages[0]["parentSchematicUuid"], "pages": pages}
        )
        schematic = m11_source.transfer(
            CLIENT, key, m11_source.net_source("sch"), uuid=pages[0]["uuid"]
        )
    activate(uid)
    src = document(key, uid)
    digest = m11_source.source_digest(src)
    raw = m05_eda.readback(CLIENT, key, uid)["readback"]
    net = m11_source.transfer(CLIENT, key, m11_source.net_source("pcb"), uuid=uid)
    pcb = nc.pcb_readback(src, raw["stack"], net, uid)
    if compare:
        if tree(key) != data or m11_source.source_digest(document(key, uid)) != digest:
            raise ValueError("PCB 取源期间文档发生变化")
        return {
            "scope": "PCB 对照，未执行 ERC 或 DRC",
            "clear": not any(pcb["issues"].values()),
        }, pcb
    placements = m06_eda.positions(CLIENT, key, uid)
    routing = m07_eda.snapshot(
        CLIENT, key, {"pcb_uuid": uid, "native_positions": placements}
    )["data"]
    final = invoke(key, m08_eda.READ, uuid=uid)
    drc = m09_eda.Native(CLIENT, key, {"pcb_uuid": uid}).scan()

    def fetch(cursor=None):
        return invoke(key, RATS, uuid=uid, cursor=cursor)

    first_page = fetch()
    rats = nc.ratlines(first_page, fetch)
    if final["uuid"] != uid:
        raise ValueError("原生检查目标板不符")
    stable = (
        tree(key) == data
        and digest == baseline[uid]
        and baseline == source()
        and raw["netlist"] == routing["netlist"]
        and Counter(map(nc.signature, final["violations"]))
        == Counter(map(nc.signature, drc))
    )
    board = nc.checked_board(
        pcb, schematic, erc, drc, rats, stable=stable, positions=placements
    )
    board["source_sha256"] = digest
    board["pages"] = len(pages)
    from assembly_review import audit as check_materials

    issues = board["issues"]
    try:
        material = check_materials(schematic, net)
    except ValueError:
        issues["material_readback"] = ["器件块不完整，供货封装未能核对"]
        material_counts = {"available": False}
    else:
        issues["material_fields"] = material["cross_side"]
        issues["package_conflicts"] = material["package_conflicts"]
        issues["mixed_land_patterns"] = material["mixed_land_patterns"]
        material_counts = {
            "available": True,
            "refs": material["refs"],
            **{k: len(v) for k, v in material.items() if isinstance(v, (list, dict))},
        }
        board["assembly"] = material
    board["clear"] = not any(issues.values())
    summary = {
        "assembly": material_counts,
        "pages": len(pages),
        "components": len(placements),
        "connected_refs": len(board["pins"]),
        "endpoints": sum(len(v) for v in board["pins"].values()),
        "pin_differences": endpoint_summary(issues["net_differences"]),
        "net_relations": {
            k: len(issues[k]) for k in ("splits", "merges", "case_variants")
        },
        "placement_only": len(issues["placement_only"]),
        "netlist_only": len(issues["netlist_only"]),
        "copper_layers": sum(x[1] == "copper" for x in board["stack"]),
        "thickness_mm": board["thickness_mm"],
        "pad_rows": board["pad_rows"],
        **{k: len(routing[k]) for k in ("lines", "arcs", "vias")},
        **{k: len(final[k]) for k in ("strings", "pours", "copper")},
        "erc": issues["erc"],
        "drc": issues["drc"],
        "drc_count": sum(issues["drc"].values()),
        "ratlines": rats,
        "source_and_checks_consistent": stable,
        "pending": [k for k, v in issues.items() if v],
        "clear": board["clear"],
        "scope": "原生只读抽查，不签发 M09 或量产放行记录",
    }
    if reference and summary["clear"]:
        summary["reference"] = reference(
            {
                "src": src,
                "stack": raw["stack"],
                "net": net,
                "drc": drc,
                "rats": first_page,
            }
        )
    return summary, board


def audit(key):
    return collect(key)[0]


def signatures(previews=False):
    required = {
        "DMT_Project": {
            "getCurrentProjectInfo": 0,
            "waitForReady": 2,
            "getReadyState": 1,
        },
        "DMT_EditorControl": {
            "openDocument": 1,
            "activateDocument": 1,
            "waitForDocumentReady": 2,
        },
        "DMT_SelectControl": {"getCurrentDocumentInfo": 0},
        "DMT_Schematic": {"getAllSchematicPagesInfo": 0},
        "DMT_Pcb": {"getAllPcbsInfo": 0, "getCurrentPcbInfo": 0},
        "SYS_FileManager": {"getDocumentSource": 0},
        "SCH_Netlist": {"getNetlist": 1},
        "PCB_Net": {"getNetlist": 1},
        "PCB_Drc": {"check": 3},
        "PCB_Document": {"getRatlines": 1, "getCalculatingRatlineStatus": 0},
        "PCB_PrimitiveString": {"getAll": 0},
        "PCB_PrimitivePour": {"getAll": 0},
        "PCB_PrimitivePoured": {"getAll": 0},
    }
    required["SYS_FileSystem"] = {
        "saveFileToFileSystem": 2,
        "existsPathInFileSystem": 1,
    }
    if previews:
        required["DMT_EditorControl"]["getCurrentRenderedAreaImage"] = 1
        required["SCH_Document"] = {"waitForAllDocsConsistent": 1}
    for cls, methods in required.items():
        for method, n in methods.items():
            doc = cli("doc", "api", "--class-name", cls, "--method-name", method)
            if not doc.get("returns") or not sum(
                p["required"] for p in doc["params"]
            ) <= n <= len(doc["params"]):
                raise ValueError(f"请核对接口 {cls}.{method}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("copies", nargs="+", type=Path)
    ap.add_argument(
        "--compare-pcb", action="store_true", help="只比较首板与后续副本，不作放行检查"
    )
    ap.add_argument(
        "--report", type=Path, help="在 .local 直属的新目录保存离线 HTML 和 JSON"
    )
    ap.add_argument(
        "--previews",
        action="store_true",
        help="配合 --report 抽取原理图预览并核对空白和重复页",
    )
    args = ap.parse_args()
    if args.previews and (not args.report or args.compare_pcb):
        ap.error("原理图预览需要 --report，不能与 --compare-pcb 混用")
    if args.compare_pcb and len(args.copies) < 2:
        ap.error("对照模式至少需要两份同源 PCB 副本")
    bridge = m01.probe(CLIENT)
    if not bridge["ready"] or bridge["result_channel"] is not True:
        raise ValueError("客户端桥接、版本或返回通道未就绪")
    signatures(args.previews)
    from review_html import payload, prepare, save

    out = prepare(m01.ROOT, args.report) if args.report else None
    baseline = None
    status = 0
    for number, path in enumerate(args.copies, 1):
        print(f"正在只读核对样板 {number}", file=sys.stderr, flush=True)
        delta = None
        with write_session(), working_copy(m01.ROOT, path) as tmp, isolated(tmp) as key:
            result, board = collect(key, compare=args.compare_pcb)
            if args.previews:
                from preview_audit import recapture

                snapshot = tree(key)
                folder = out / f"pages-{number:02}"
                folder.mkdir()

                def capture(code, **kw):
                    return invoke(key, code, **kw)

                paths, previews = recapture(
                    capture, snapshot["id"], snapshot["pages"], {}, folder, attempts=3
                )
                if tree(key) != snapshot:
                    raise ValueError("生成预览时工程已变化")
                result["previews"] = {
                    "count": len(paths),
                    "pending": len(previews["pending"]),
                }
                for item in snapshot["pages"]:
                    uid = item["uuid"]
                    previews["previews"][uid].update(
                        name=item["name"], file=paths[uid].name
                    )
                with (folder / "index.json").open("x", encoding="utf8") as stream:
                    json.dump(previews, stream, ensure_ascii=False, indent=2)
                if not previews["complete"]:
                    board["issues"]["previews"] = previews["pending"]
                    result["pending"].append("previews")
                    result["clear"] = board["clear"] = False
        if args.compare_pcb:
            if baseline is None:
                baseline = board
            delta = nc.board_delta(baseline, board)
            before = (baseline["anchors"], baseline["pins"])
            after = (board["anchors"], board["pins"])
            result.update(
                baseline=number == 1,
                differences=compare_boards(before, after),
                changes={
                    k: len(v) if isinstance(v, list) else 1 for k, v in delta.items()
                },
                pending=[k for k, v in board["issues"].items() if v],
            )
            if delta:
                result["clear"] = False
                status = 2
        if out:
            save(out, number, payload(path.stem, result, board, delta))
        print(
            json.dumps(
                dict(
                    result,
                    index=number,
                    bridge=bridge["bridge_version"],
                    session_closed=True,
                ),
                ensure_ascii=False,
            ),
            flush=True,
        )
        if not result["clear"]:
            status = 2
    return status


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        print(
            "客户端检查未完成",
            type(exc).__name__,
            str(exc) if isinstance(exc, ValueError) else "请核对会话、路径与客户端接口",
            file=sys.stderr,
        )
        sys.exit(1)
