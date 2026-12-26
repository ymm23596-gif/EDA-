"""S13 只读采集、提取资产、跨板适配及回归复核。"""

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from m02 import ROOT, read_json
from m10 import digest, eligible
from s13_adapt import adapt
from s13_source import capture, extract, local, need, validate_bench


def select(plan, context):
    choice = plan.get("s13")
    if not choice:
        return None
    req = read_json(local(choice["file"], plan["data_kind"]))
    need(req["data_kind"] == plan["data_kind"], "案例不能混入真实工程")
    transfer = adapt(req, extract(req))
    if "host" in req:
        merge(transfer, req["host"])
    need(
        transfer["id"] == choice["id"]
        and transfer["target"]["requirements_baseline"] == context["requirements_baseline"],
        "移植基线变化",
    )
    rows = {p["code"]: p for p in plan["parts"]}
    counts = Counter(p["code"] for p in transfer["components"].values())
    for p in transfer["components"].values():
        row = rows[p["code"]]
        need(
            row["quantity"] >= counts[p["code"]]
            and row["mpn"] == p["mpn"]
            and row["package"].strip().upper() == p["package"]
            and row["editor_ref"] == p["library_ref"]
            and set(row["pins"]["datasheet"]) == set(p["pins"]),
            "移植物料或引脚与 M02 不符",
        )
    return transfer


def schematic(move, drawing, components):
    target = move["target"]
    need(
        drawing["s13_id"] == move["id"]
        and drawing["project"] == target["project"]
        and drawing["revision"] == target["version"]
        and drawing["board"] == target["board"],
        "原理图目标或版本不符",
    )
    internal = {v for k, v in move["net_map"].items() if k not in target["ports"]}
    for ref, obj in components.items():
        if ref not in move["components"]:
            need(
                not internal.intersection(p.get("net") for p in obj["pins"].values()),
                "内部网络被外部接入",
            )
    for ref, p in move["components"].items():
        item = components[ref]
        need(
            item["code"] == p["code"]
            and item["package"] == p["package"]
            and {k: v.get("net") for k, v in item["pins"].items()} == p["pins"],
            ref + " 移植网络或器件不符",
        )
        if p.get("unit") in ("ohm", "nF"):
            key = "resistance" if p["unit"] == "ohm" else "capacitance"
            need(item[key] == f"{p['value']:g}{p['unit']}", ref + " 计算值未同步")


def placement(move, layout):
    from m06_geometry import polygon

    t = move["target"]
    need(
        layout["s13_id"] == move["id"]
        and polygon(layout["outline"]).equals(polygon(t["outline"]))
        and layout["holes"] == t["holes"],
        "移植区域或工程版本已改变",
    )
    for ref, p in move["layout"].items():
        item = layout["parts"][ref]
        need(
            all(item[k] == p[k] for k in ("zone", "role", "package", "pads"))
            and polygon(item["body"]).equals(polygon(p["body"]))
            and polygon(layout["zones"][p["zone"]]).equals(polygon(t["zones"][p["zone"]])),
            ref + " 实际摆位与移植方案不符",
        )


def regression(state, review):
    import s10

    sch, layout, wiring, fin = (state[k] for k in ("schematic", "layout", "routing", "finishing"))
    h = sch["handoff"]
    move = h["S13"]
    target = move["target"]
    kind = move["data_kind"]
    need(
        eligible(review)
        and all(
            x["data_kind"] == kind and x["review_ready"] is True
            for x in (sch, layout, wiring, fin, review)
        )
        and not sch["erc"]["errors"]
        and not sch["erc"]["violations"]
        and wiring["metrics"]["coverage_pct"] == 100,
        "等待本版完整 ERC、布通和 DRC 清零",
    )
    need(
        move["id"] == digest({k: v for k, v in move.items() if k != "id"})
        and state["requirements_baseline"] == target["requirements_baseline"]
        and sch["revision"] == target["version"]
        and h["board"] == target["board"]
        and sch["fingerprint"] == layout["fingerprint"]
        and layout["layout_digest"] == wiring["layout_digest"]
        and layout["handoff"]["M07"]["s13_id"] == move["id"]
        and wiring["routing_digest"] == fin["handoff"]["M09"]["routing_digest"]
        and fin["finish_digest"] == review["finish_digest"]
        and review["pcb_uuid"]
        == fin["handoff"]["M09"]["pcb_uuid"]
        == wiring["handoff"]["M08"]["pcb_uuid"],
        "工程、移植版本或回归证据不匹配",
    )
    for ref, p in move["components"].items():
        need(
            h["part_codes"][ref] == p["code"] and h["pin_nets"][ref] == p["pins"],
            ref + " 回归网络不一致",
        )
    margin = s10.guard(dict(state, drc_review=review))
    refs = set(move["components"])
    need(
        margin
        and any(
            any(site.split(".")[0] in refs for site in check.get("sites", []))
            for check in margin["checks"]
        ),
        "缺本子系统的 S10 裕量复核",
    )
    sources = review["handoff"]["M11"]["sources"]
    need(sources, "清零后未封存")
    proof = digest(
        [
            move["id"],
            sch["fingerprint"],
            layout["layout_digest"],
            wiring["routing_digest"],
            review["finish_digest"],
            sources,
            margin["digest"],
            review["rounds"],
        ]
    )
    return {
        "id": move["id"],
        "asset_id": move["asset_id"],
        "version": target["version"],
        "binding": proof,
        "grade": "参考级",
        "checks": len(margin["checks"]),
        "metrics": move["metrics"],
    }


def guard(state):
    review = state["drc_review"]
    proof = (review.get("handoff") or {}).get("S13")
    move = ((state.get("schematic") or {}).get("handoff") or {}).get("S13")
    if not move and not proof:
        return None
    need(move and proof and regression(state, review) == proof, "移植回归失效，需重新执行 M09 与 S10")
    return proof


def qualify(move, state, bench=None):
    proof = guard(state)
    need(proof and proof["id"] == move["id"], "缺本次完整回归")
    if bench is None:
        return proof
    need(isinstance(bench,dict) and bool(bench),"实板证据为空")
    kind = move["data_kind"]
    row = validate_bench(bench, kind, proof["binding"], proof["version"], move["name"])
    if kind == "project":
        from s7 import verify_sample

        verify_sample(state, row["sample"], proof["version"])
    return dict(proof, grade="已验证" if kind == "project" else "参考级", bench=bench)


def drafts(move):
    t = move["target"]
    components = {}
    for ref, p in move["components"].items():
        obj = {
            "ref": ref,
            "code": p["code"],
            "package": p["package"],
            "mpn": p["mpn"],
            "editor_ref": p["library_ref"],
            "pins": {k: {"net": v, "nc": v is None} for k, v in p["pins"].items()},
        }
        if p.get("unit") in ("ohm", "nF"):
            key = "resistance" if p["unit"] == "ohm" else "capacitance"
            obj[key] = f"{p['value']:g}{p['unit']}"
        components[ref] = obj
    sch = {
        "s13_id": move["id"],
        "revision": t["version"],
        "board": t["board"],
        "project": t["project"],
        "data_kind": move["data_kind"],
        "components": components,
    }
    pcb = {
        "s13_id": move["id"],
        "outline": t["outline"],
        "holes": t["holes"],
        "parts": move["layout"],
        "zones": t["zones"],
    }
    schematic(move, sch, components)
    placement(move, pcb)
    return sch, pcb


def merge(move, board):
    t = move["target"]
    need(
        digest(board) == move["host_digest"]
        and board["board"] == t["board"]
        and board["version"] == t["version"]
        and board["data_kind"] == move["data_kind"]
        and board["requirements"] == t["requirements_baseline"]
        and set(board["components"]) == set(t["existing_refs"])
        and set(board["networks"]) == set(t["existing_nets"]),
        "目标板声明与移植基线不符",
    )
    nets = dict(board["networks"])
    for name, net in move["net_map"].items():
        if name in t["ports"]:
            need(
                net in nets and nets[net]["kind"] == t["ports"][name]["network_kind"],
                net + " 目标端口类型不符",
            )
        else:
            nets[net] = t["internal_networks"][name]
    addition = {
        r: {k: p[k] for k in ("code", "package", "pins")} for r, p in move["components"].items()
    }
    return dict(
        board, components={**board["components"], **addition}, networks=nets, s13_id=move["id"]
    )


def save(parent, files):
    from m13_runtime import write_session

    folder = parent / digest(files)
    with write_session():
        need(
            parent.resolve().is_relative_to(ROOT) and folder.resolve().parent == parent.resolve(),
            "输出越界",
        )
        parent.mkdir(parents=True, exist_ok=True)
        if folder.exists():
            need(all(read_json(folder / name) == data for name, data in files.items()), "存档已变化")
        else:
            with TemporaryDirectory(dir=parent) as tmp:
                stage = Path(tmp) / "entry"
                stage.mkdir()
                for name, data in files.items():
                    (stage / name).write_text(
                        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                        encoding="utf8",
                        newline="\n",
                    )
                stage.rename(folder)
    return folder.relative_to(ROOT).as_posix()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path, nargs="?")
    parser.add_argument(
        "--list", action="store_true", help="列出本地资产索引，使用前仍重新核对原始证据"
    )
    parser.add_argument("--capture", metavar="SESSION")
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--state", type=Path)
    parser.add_argument("--bench", type=Path)
    args = parser.parse_args()
    if args.list:
        if args.request or args.capture or args.build or args.state or args.bench:
            parser.error("列出索引时请单独使用 --list")
        from m10 import file_digest

        for path in sorted((ROOT / "projects/s13-local/library").glob("*/Asset.json")):
            item = read_json(local(path, "project"))
            print(
                json.dumps(
                    {
                        "name": item["name"],
                        "version": item["source"]["version"],
                        "recorded_grade": item["grade"],
                        "ports": list(item["ports"]),
                        "asset_ref": {
                            "file": path.relative_to(ROOT).as_posix(),
                            "sha256": file_digest(path),
                        },
                    },
                    ensure_ascii=False,
                )
            )
        return
    if not args.request:
        parser.error("缺少采集、提取或移植请求")
    path = args.request.resolve()
    kind = "fixture" if path.is_relative_to(ROOT / "tests") else "project"
    req = read_json(local(path, kind))
    need(kind == req["data_kind"], "工程与案例目录不符")
    base = path.parent / "library" if kind == "fixture" else ROOT / "projects/s13-local/library"
    if args.capture:
        need(
            kind == "project" and not (args.build or args.state or args.bench),
            "采集仅适用于独立真实工程",
        )
        snapshot = capture(req["source"], args.capture)
        print(save(base / "captures", {"Snapshot.json": snapshot}))
        return
    asset = extract(req)
    files = {"Asset.json": asset}
    if "target" in req:
        move = adapt(req, asset)
        sch, pcb = drafts(move)
        files.update({"Transfer.json": move, "M04.draft.json": sch, "M06.draft.json": pcb})
        if "host" in req:
            files["Board.draft.json"] = merge(move, req["host"])
        if args.state:
            from m10 import file_digest

            state = read_json(local(args.state, kind))
            bench = None
            if args.bench:
                f = local(args.bench, kind)
                bench = {"file": f.relative_to(ROOT).as_posix(), "sha256": file_digest(f)}
            files["Regression.json"] = qualify(move, state, bench)
    need(
        (not args.bench or args.state) and (not args.state or "target" in req),
        "验收必须指定目标和回归状态",
    )
    print(save(base, files) if args.build else json.dumps(files, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        ArithmeticError,
        OSError,
        IndexError,
        subprocess.SubprocessError,
    ) as exc:
        raise SystemExit("S13 暂停，请核实版本、来源与移植依据。" + str(exc)) from exc
