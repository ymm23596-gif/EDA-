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
from m13_runtime import write_session
from m18_facts import net_map

CLIENT = "lceda-pro"
TREE = """
const p=eda.dmt_Project,id=(await p.getCurrentProjectInfo())?.uuid;
if (!id || !await p.waitForReady(id,2000)) return null;
const pages=await eda.dmt_Schematic.getAllSchematicPagesInfo();
const boards=await eda.dmt_Pcb.getAllPcbsInfo();
if (!pages?.length || !boards?.length) return null;
if ((await p.getCurrentProjectInfo())?.uuid!==id) throw Error("工程切换");
return {id, pages:pages.map(({uuid,name,parentSchematicUuid})=>({uuid,name,parentSchematicUuid})),
 boards:boards.map(({uuid,parentProjectUuid})=>({uuid,parentProjectUuid}))};
"""
OPEN = """
const {id,uuid}=__CLI__.args,c=eda.dmt_EditorControl;
if((await eda.dmt_Project.getCurrentProjectInfo())?.uuid!==id) throw Error("工程切换");
const tab=await c.openDocument(uuid);
if(!tab || !await c.waitForDocumentReady(tab,12000)) throw Error("画布未就绪");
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
        "invoke", "--session", key, "--timeout", "25000", "--code", code, "--args", json.dumps(args)
    )


def active():
    return {s["sessionId"]: s for s in cli("session", "list") if s.get("status") == "alive"}


def bound(row, path):
    return bool(row.get("path")) and Path(row["path"]).resolve() == path


@contextmanager
def isolated(path):
    path = path.resolve(strict=True)
    if (
        path.suffix.lower() not in (".eprj2", ".eprj3")
        or not path.is_file()
        or not path.is_relative_to(m01.ROOT.resolve())
    ):
        raise ValueError("请提供工作仓库内的 .eprj2 或 .eprj3 测试副本")
    before = active()
    if any(bound(r, path) for r in before.values()):
        raise ValueError("此副本已有活动会话")
    new = cli("open", "--path", str(path), "--headless", "true")
    key = new["sessionId"] if isinstance(new, dict) else new

    def owned():
        row = active().get(key, {})
        return (
            key not in before
            and row.get("origin") == "cli"
            and row.get("headless") is True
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
    for _ in range(16):
        value = invoke(key, TREE)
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


def compare_pins(schematic, pcb):
    """逐脚核对原生网名。仅返回差异计数，不公开项目网络或料号。"""
    def endpoints(pins):
        return {(ref, pin): net for ref, row in pins.items() for pin, net in row.items()}

    left, right = endpoints(schematic), endpoints(pcb)
    return {
        "schematic_only": len(left.keys() - right.keys()),
        "pcb_only": len(right.keys() - left.keys()),
        "net_mismatch": sum(left[k] != right[k] for k in left.keys() & right.keys()),
    }


def pcb_snapshot(key):
    """只读对照所需的位号、锚点与引脚。不会输出原始设计。"""
    data = tree(key)
    uid = data["boards"][0]["uuid"]
    if invoke(key, OPEN, id=data["id"], uuid=uid) is not True:
        raise ValueError("活动 PCB 不符")
    positions = m06_eda.positions(CLIENT, key, uid)
    pins = net_map(invoke(key, NET, uuid=uid))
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


def audit(key):
    data = tree(key)
    pages = data["pages"]
    uid = data["boards"][0]["uuid"]
    project = data["id"]

    def activate(uuid):
        if invoke(key, OPEN, id=project, uuid=uuid) is not True:
            raise ValueError("活动图页或所属工程不符")

    def source():
        return m11_source.sources(CLIENT, key, key, uid, pages)

    activate(pages[0]["uuid"])
    baseline = source()
    erc = m04_eda.native_check(CLIENT, key, dict(uuid=pages[0]["parentSchematicUuid"], pages=pages))
    schematic = net_map(invoke(key, "return await eda.sch_Netlist.getNetlist('Protel2');"))
    activate(uid)
    raw = m05_eda.readback(CLIENT, key, uid)["readback"]
    placements = m06_eda.positions(CLIENT, key, uid)
    routing = m07_eda.snapshot(CLIENT, key, dict(pcb_uuid=uid, native_positions=placements))["data"]
    final = invoke(key, m08_eda.READ, uuid=uid)
    drc = m09_eda.Native(CLIENT, key, dict(pcb_uuid=uid)).scan()
    pins = net_map(invoke(key, NET, uuid=uid))
    if not isinstance(erc, list) or not isinstance(drc, list) or final["uuid"] != uid:
        raise ValueError("原生检查未返回有效的目标板结果")
    differences = compare_pins(schematic, pins)
    missing = sorted(placements.keys() - pins.keys())
    extra = sorted(pins.keys() - placements.keys())

    def counts(rows):
        return Counter(r.get("errorType") or r.get("rule") or "unknown" for r in rows)

    stable = (
        tree(key) == data
        and baseline == source()
        and raw["netlist"] == routing["netlist"]
        and counts(final["violations"]) == counts(drc)
    )
    return {
        "pages": len(pages),
        "components": len(placements),
        "connected_refs": len(pins),
        "endpoints": sum(len(v) for v in pins.values()),
        "pin_differences": differences,
        "placement_only": len(missing),
        "netlist_only": len(extra),
        "copper_layers": sum(x.get("kind") == "copper" for x in raw["stack"]["layers"]),
        **{k: len(routing[k]) for k in ("lines", "arcs", "vias")},
        **{k: len(final[k]) for k in ("strings", "pours", "copper")},
        "erc": dict(Counter(r.get("type", "unknown") for r in erc)),
        "drc": dict(counts(drc)),
        "drc_count": len(drc),
        "source_and_checks_consistent": stable,
        "clear": stable and not (erc or drc or missing or extra or any(differences.values())),
        "scope": "原生只读抽查，不签发 M09 或量产放行记录",
    }


def signatures():
    required = {
        "DMT_Project": {"getCurrentProjectInfo": 0, "waitForReady": 2},
        "DMT_EditorControl": {"openDocument": 1, "waitForDocumentReady": 2},
        "DMT_SelectControl": {"getCurrentDocumentInfo": 0},
        "DMT_Schematic": {"getAllSchematicPagesInfo": 0},
        "DMT_Pcb": {"getAllPcbsInfo": 0, "getCurrentPcbInfo": 0},
        "SYS_FileManager": {"getDocumentSource": 0},
        "SCH_Netlist": {"getNetlist": 1},
        "PCB_Net": {"getNetlist": 1},
        "PCB_Drc": {"check": 3},
        "PCB_PrimitiveString": {"getAll": 0},
        "PCB_PrimitivePour": {"getAll": 0},
        "PCB_PrimitivePoured": {"getAll": 0},
    }
    for cls, methods in required.items():
        for method, n in methods.items():
            doc = cli("doc", "api", "--class-name", cls, "--method-name", method)
            if not doc.get("returns") or not sum(p["required"] for p in doc["params"]) <= n <= len(
                doc["params"]
            ):
                raise ValueError(f"请核对接口 {cls}.{method}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("copies", nargs="+", type=Path)
    ap.add_argument("--compare-pcb", action="store_true", help="只比较首板与后续副本，不作放行检查")
    args = ap.parse_args()
    if args.compare_pcb and len(args.copies) < 2:
        ap.error("对照模式至少需要两份同源 PCB 副本")
    bridge = m01.probe(CLIENT)
    if not bridge["ready"] or bridge["result_channel"] is not True:
        raise ValueError("客户端桥接、版本或返回通道未就绪")
    signatures()
    baseline = None
    status = 0
    for number, path in enumerate(args.copies, 1):
        print(f"正在只读核对样板 {number}", file=sys.stderr, flush=True)
        with write_session(), isolated(path) as key:
            if args.compare_pcb:
                snapshot = pcb_snapshot(key)
                if baseline is None:
                    baseline = snapshot
                delta = compare_boards(baseline, snapshot)
                result = dict(
                    scope="只与第 1 份 PCB 对照，未执行 ERC 或 DRC",
                    baseline=number == 1, differences=delta,
                )
            else:
                result = audit(key)
        print(
            json.dumps(
                dict(result, index=number, bridge=bridge["bridge_version"], session_closed=True),
                ensure_ascii=False,
            ),
            flush=True,
        )
        if args.compare_pcb:
            if any(result["differences"].values()):
                status = 2
        elif not result["clear"]:
            status = 2
    return status


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as exc:
        print(
            "客户端检查未完成",
            type(exc).__name__,
            str(exc) if isinstance(exc, ValueError) else "请核对会话、路径与客户端接口",
            file=sys.stderr,
        )
        sys.exit(1)
