"""Only import generated packages in new offline CLI sessions, capture and check."""

import base64
import json
from pathlib import Path
import time

IMPORT = """
if(await eda.dmt_Project.getCurrentProjectInfo())throw Error("窗口非空");
const file=new File([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],"Design.epro2");
return !!await eda.sys_FileManager.importProjectByProjectFile(file,"JLCEDA Pro",undefined,
 {operation:"Offline Client Local Path",folderPath:folder,fileFormat:"eprj3"});
"""


def check(folder, art, progress=print):
    from desktop_engine import dependencies

    dependencies()
    import client_audit as ca
    from preview_audit import CAPTURE

    folder = Path(folder).resolve(strict=True)
    if not folder.is_relative_to((ca.m01.ROOT / ".local").resolve()):
        raise ValueError("只允许本地独立副本")
    dest = folder / "native"
    package = folder / "Design.epro2"
    if package.is_symlink() or package.stat().st_size > 700000:
        raise ValueError("包超出本地桥接限制")
    data = base64.b64encode(package.read_bytes()).decode()
    with ca.write_session():
        progress("核对官方接口，导入独立离线工程")
        for cls, method, count in [
            ("SYS_FileManager", "importProjectByProjectFile", 4),
            ("DMT_EditorControl", "getCurrentRenderedAreaImage", 1),
            ("PCB_Document", "zoomToBoardOutline", 0),
        ]:
            doc = ca.cli("doc", "api", "--class-name", cls, "--method-name", method)
            if not doc["returns"] or not sum(
                p["required"] for p in doc["params"]
            ) <= count <= len(doc["params"]):
                raise ValueError("接口签名变化")
        dest.mkdir()
        script = dest / "transfer.js"
        with script.open("x", encoding="utf8") as f:
            f.write(
                "const data="
                + json.dumps(data)
                + ",folder="
                + json.dumps(dest.as_posix())
                + ";\n"
                + IMPORT
            )
        before = ca.active()
        obj = ca.cli("open", "--mode", "offline", "--headless", "true")
        key = obj["sessionId"] if isinstance(obj, dict) else obj

        def own():
            row = ca.active().get(key, {})
            return (
                key not in before
                and row.get("origin") == "cli"
                and row.get("headless") is True
            )

        if not own():
            raise ValueError("无法确认导入窗口归属")
        try:
            if (
                ca.cli(
                    "invoke",
                    "--session",
                    key,
                    "--code-file",
                    str(script),
                    "--timeout",
                    "24000",
                )
                is not True
            ):
                raise ValueError("导入失败")
        finally:
            if own():
                ca.cli("session", "close", "--session", key, "--destroy", "true")
            script.unlink(missing_ok=True)
        files = list(dest.rglob("*.eprj3"))
        if len(files) != 1 or not files[0].resolve().is_relative_to(dest):
            raise ValueError("工程数量或归属不符")
        with ca.isolated(files[0], offline=True) as key:
            if art:
                script = ca.TREE.replace("!pages?.length || ", "").replace(
                    "pages.map", "(pages||[]).map"
                )
                for _ in range(15):
                    tree = ca.invoke(key, script)
                    if tree and tree.get("id"):
                        break
                    time.sleep(1)
                else:
                    raise ValueError("艺板未就绪")
            else:
                tree = ca.tree(key)
            if len(tree["boards"]) != 1 or (not art and len(tree["pages"]) != 2):
                raise ValueError("图页数量不符")
            captures = []
            for idx, info in enumerate(tree["pages"] + tree["boards"]):
                pcb = idx == len(tree["pages"])
                path = folder / ("pcb.png" if pcb else f"sch{idx + 1}.png")
                code = CAPTURE
                if pcb:
                    code = (
                        code[: code.index("const r=")]
                        + "await eda.pcb_Document.zoomToBoardOutline();\n"
                        + code[code.index("await new Promise") :]
                    )
                from PIL import Image, ImageChops

                for retry in range(3):
                    temp = folder / ("capture-" + str(retry) + "-" + path.name)
                    row = ca.invoke(
                        key,
                        code.replace("650", "1700"),
                        project=tree["id"],
                        uuid=info["uuid"],
                        path=temp.as_posix(),
                    )
                    if row[
                        "size"
                    ] != temp.stat().st_size or not temp.read_bytes().startswith(
                        b"\x89PNG"
                    ):
                        raise ValueError("未取得完整画布图")
                    with Image.open(temp) as im:
                        r, g, b = im.convert("RGB").split()
                        ink = (
                            ImageChops.subtract(g, b)
                            if art
                            else ImageChops.difference(r, b)
                        )
                        if sum(ink.histogram()[75:]) > 500:
                            break
                    time.sleep(1)
                else:
                    raise ValueError("未找到足够的可见图元，保留现场待复核")
                if path.exists():
                    raise ValueError("输出已存在")
                temp.rename(path)
                captures.append(path.name)
                progress("画布已保存 " + path.name)
                if hasattr(progress, "capture"):
                    progress.capture(path)
            if art:
                result = {
                    "art_only": True,
                    "release": False,
                    "scope": "仅装饰层，未做电气放行",
                }
            else:
                progress("正在复核原生 ERC、DRC、飞线和网表")
                result = quick_check(ca, key, tree)
            result.update(
                images=captures, project=files[0].relative_to(folder).as_posix()
            )
            return result


def quick_check(ca, key, tree):
    """Batch native checks with before/after tab binding. Never sign M09."""
    from m18_facts import net_map

    def scan(page, pcb):
        code = ca.OPEN.replace(
            "return doc?.uuid===uuid && doc?.parentProjectUuid===id;",
            """
if(doc?.uuid!==uuid || doc?.parentProjectUuid!==id)throw Error("画布归属变化");
await new Promise(resolve=>setTimeout(resolve,1300));
const pcb=__CLI__.args.pcb;
const errors=await (pcb ? eda.pcb_Drc : eda.sch_Drc).check(true,false,true);
const net=await (pcb ? eda.pcb_Net : eda.sch_Netlist).getNetlist("Protel2");
if(!Array.isArray(errors)||!net)throw Error("检查未返回结果");
const rats=pcb ? await eda.pcb_Document.getRatlines({}) : null;
if(pcb && await eda.pcb_Document.getCalculatingRatlineStatus()!=="active")throw Error("飞线未启用");
if((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==uuid)throw Error("检查中切换");
return {net,errors,rats};
""",
        )
        return ca.invoke(key, code, id=tree["id"], uuid=page["uuid"], pcb=pcb)

    sch = scan(tree["pages"][0], False)
    pcb = scan(tree["boards"][0], True)
    a, b = [net_map(d["net"], strict=True) for d in (sch, pcb)]
    count = pcb["rats"]["total"]
    return dict(
        erc=sch["errors"],
        drc=pcb["errors"],
        ratlines=count,
        net_match=bool(a) and a == b,
        release=False,
        clear=bool(a)
        and a == b
        and not sch["errors"]
        and not pcb["errors"]
        and count == 0
        and pcb["rats"]["items"] == []
        and not pcb["rats"]["hasMore"],
    )
