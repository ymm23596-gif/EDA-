"""公开样板的离线副本操作。只接受固定样板和解释后的接线规则。"""

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import controller
import schematic_style
from eda_agent import CHIPS, ROOT, STYLES, pretty
from review_copy import inventory, plain, workspace

SCRIPT = ROOT / "src/stm32/schematic.js"
RESTORE = SCRIPT.with_name("restore_mount.js")
DOCS = {
    "PCB_Document": {"save": 0},
    "PCB_PrimitiveComponent": {"getAll": 0, "modify": 2},
    "SCH_PrimitiveComponent": {
        "get": 1,
        "getAll": 0,
        "getAllPinsByPrimitiveId": 1,
        "createNetFlag": 5,
        "createNetPort": 5,
    },
    "SCH_PrimitiveWire": {"create": 2},
    "SCH_PrimitiveAttribute": {"modify": 2},
    "SYS_FileManager": {"setDocumentSource": 1},
    "SCH_Document": {"save": 0, "waitForAllDocsConsistent": 0},
}


def ensure(ok, why):
    if not ok:
        raise ValueError(why)


def prepare(chip, style=None, rules=None):
    ensure(chip in CHIPS, "仅限内置公开样板")
    name = "STM32F103" + chip
    folder = ROOT / "projects" / name / name
    for directory in (
        ROOT / "projects",
        folder.parent,
        folder,
        ROOT / "projects/STM32",
    ):
        plain(directory)
    board = folder / (name + ".eprj3")
    inputs = inventory(folder)
    ensure(
        [f for f in inputs if f.suffix.lower() in {".eprj2", ".eprj3"}] == [board],
        "样板文件不完整",
    )
    spec = ROOT / "projects/STM32" / (chip + ".json")
    plain(spec)
    data = controller.read_json(spec)
    ensure(
        data["chip"] == chip and {p["page"] for p in data["parts"].values()} == {0, 1},
        "声明与样板不符",
    )
    wiring = None
    if style is not None:
        ensure(style in STYLES, "请先选择画法")
        wiring = schematic_style.plan(data, style, rules, announce=False)
    else:
        ensure(not rules, "只读核对不能指定接线规则")
    digest = hashlib.sha256(
        pretty(
            [
                chip,
                [(f.relative_to(folder).as_posix(), v[2]) for f, v in inputs.items()],
                data,
                wiring,
                SCRIPT.read_text(encoding="utf8"),
                RESTORE.read_text(encoding="utf8"),
            ]
        ).encode()
    ).hexdigest()
    return board, inputs, data, wiring, digest


def preview(chip, style=None, rules=None):
    board, _, data, plan, token = prepare(chip, style, rules)
    return {
        "target": board.stem,
        "operation": "重画两页接线，交叉核对并恢复损坏的安装方式，重开检查"
        if plan
        else "只读检查副本",
        "style": plan["style"] if plan else None,
        "warning": plan and plan["warning"],
        "components": len(data["parts"]),
        "source": "公开样板",
        "output": ".local/board-*/",
        "approval": token,
    }


def copy_board(source, inputs, folder):
    for path, (size, _, sha) in inputs.items():
        dest = folder / path.relative_to(source.parent)
        dest.parent.mkdir(parents=True, exist_ok=True)
        plain(path)
        with path.open("rb") as f, dest.open("xb") as out:
            shutil.copyfileobj(f, out)
        with dest.open("rb") as f:
            ensure(
                dest.stat().st_size == size
                and hashlib.file_digest(f, "sha256").hexdigest() == sha,
                "样板已变化，请重新预览",
            )
    return folder / source.name


def check_api(ca):
    ca.signatures()
    for cls, methods in DOCS.items():
        for name, n in methods.items():
            d = ca.cli("doc", "api", "--class-name", cls, "--method-name", name)
            ensure(
                d.get("returns")
                and sum(p["required"] for p in d["params"]) <= n <= len(d["params"]),
                "请核对客户端接口 " + cls + "." + name,
            )


def redraw(ca, key, target, data, wiring, job, progress):
    tree = ca.tree(key)
    ensure(len(tree["pages"]) == 2, "样板图页数变化")
    seen = set()
    result = []
    for page in tree["pages"]:
        uid = page["uuid"]
        ensure(
            ca.bound(ca.active()[key], target)
            and ca.invoke(key, ca.OPEN, id=tree["id"], uuid=uid) is True,
            "活动工程或画布变化",
        )
        refs = ca.invoke(
            key,
            """const items=await eda.sch_PrimitiveComponent.getAll();
return items.map(c=>c.getState_Designator()).filter(Boolean);""",
        )
        matches = [
            idx
            for idx in (0, 1)
            if sorted(refs)
            == sorted(k for k, v in data["parts"].items() if v["page"] == idx)
        ]
        ensure(len(matches) == 1 and matches[0] not in seen, "图页位号与样板不符")
        idx = matches[0]
        seen.add(idx)
        progress("重绘 " + ("电源与控制" if idx else "主控与接口"))
        args = {
            "projectId": tree["id"],
            "uuid": uid,
            "rewire": True,
            "model": data["chip"],
            "pageIndex": idx,
            "parts": [p for p in data["parts"].values() if p["page"] == idx],
            "wiring": wiring,
            "frames": [],
            "notes": [],
        }
        script = job / f"page-{idx}.js"
        text = (
            "const sc=eda.sch_PrimitiveComponent,doc=eda.sch_Document,a="
            + json.dumps(args)
            + ";\n"
        )
        with script.open("x", encoding="utf8") as f:
            f.write(text + SCRIPT.read_text(encoding="utf8"))
        ensure(ca.bound(ca.active()[key], target), "会话路径变更")
        row = ca.cli(
            "invoke", "--session", key, "--timeout", "25000", "--code-file", str(script)
        )
        ensure(
            sorted(row["placed"]) == sorted(refs)
            and row["style"] == wiring["style"]
            and row["wires"] > 0,
            "重绘结果回读失败",
        )
        result.append(
            {
                "page": idx + 1,
                **{k: row[k] for k in ("wires", "labels", "nc", "recovered")},
            }
        )
    changes = [item for row in result for item in row["recovered"]]
    if changes:
        progress("核对 PCB 副本相同位号的安装方式，保持布线与布局")
        uid = tree["boards"][0]["uuid"]
        ensure(
            ca.bound(ca.active()[key], target)
            and ca.invoke(key, ca.OPEN, id=tree["id"], uuid=uid) is True,
            "活动 PCB 或副本变化",
        )
        count = ca.invoke(
            key,
            RESTORE.read_text(encoding="utf8"),
            id=tree["id"],
            uuid=uid,
            recoveries=changes,
        )
        ensure(count == len(changes), "安装方式核对数量不符")
    return result


def execute(chip, approval, style=None, rules=None, progress=print):
    source, inputs, data, plan, digest = prepare(chip, style, rules)
    ensure(approval == digest, "操作或样板已变化，请重新预览")
    from desktop_engine import dependencies

    dependencies()
    import client_audit as ca

    with ca.write_session():
        job = Path(tempfile.mkdtemp(dir=workspace(ROOT), prefix="board-"))
        progress("独立副本 " + job.name + " · 尚未验证")
        target = copy_board(source, inputs, job / "project")
        try:
            with ca.isolated(target, offline=True) as key:
                bridge = ca.m01.probe(ca.CLIENT)
                ensure(bridge["ready"], "专业版桥接结果通道未就绪")
                progress("核对官方接口和工程归属")
                if plan:
                    check_api(ca)
                    ensure(prepare(chip, style, rules)[-1] == digest, "绘图条件已变化")
                    pages = redraw(ca, key, target, data, plan, job, progress)
                else:
                    ca.signatures()
                    pages = []
                    progress("读取原生 ERC、DRC、飞线及逐脚网表")
                    result = ca.audit(key)
            if plan:
                progress("重新打开副本，检查 ERC、DRC、飞线与逐脚网表")
                with ca.isolated(target, offline=True) as key:
                    ensure(ca.m01.probe(ca.CLIENT)["ready"], "重开后结果通道不可用")
                    result = ca.audit(key)
        finally:
            ensure(
                inputs == inventory(source.parent),
                "源文件在任务中发生变化，本次检查失效",
            )
        summary = {
            "project": target.relative_to(ROOT).as_posix(),
            "operation": style or "检查",
            "actual_style": plan and plan["style"],
            "rewired": pages,
            "approval": digest,
            "bridge": bridge["bridge_version"],
            "source_unchanged": True,
            "review": result,
        }
        with (job / "review.json").open("x", encoding="utf8") as f:
            f.write(pretty(summary))
        return summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("chip", choices=CHIPS)
    cli.add_argument("--style", choices=STYLES)
    cli.add_argument("--rules", help="其它画法的 JSON 规则")
    cli.add_argument("--confirm", help="用户确认本次预览的 approval")
    args = cli.parse_args()
    rules = controller.loads(args.rules) if args.rules else None
    if not args.confirm:
        print(pretty(preview(args.chip, args.style, rules)))
        return 0
    result = execute(
        args.chip, args.confirm, args.style, rules, lambda t: print(t, flush=True)
    )
    print(pretty(result))
    return 0 if result["review"]["clear"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError,ValueError,RuntimeError,ImportError,TypeError,KeyError) as error:
        sys.exit("未取得通过记录，请检查独立副本及本地环境。"+str(error)[:240])
