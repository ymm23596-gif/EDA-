"""核对专业版画布预览的内容与图页归属。非空不等于视觉验收通过。"""

import hashlib
from collections import defaultdict
from pathlib import Path

from native_checks import require


def inspect_png(path):
    from PIL import Image

    with Image.open(path) as im:
        require(im.format == "PNG" and getattr(im, "n_frames", 1) == 1, "需要单帧 PNG")
        width, height = im.size
        require(0 < width * height <= 40000000, "预览尺寸超出范围")
        im.verify()
    with Image.open(path) as im:
        rgba = im.convert("RGBA")
        alpha = rgba.getchannel("A")
        reason = None
        if alpha.getbbox() is None:
            reason = "透明画布"
        else:
            visible = Image.new("RGB", rgba.size, "white")
            visible.paste(rgba, mask=alpha)
            if all(lo == hi for lo, hi in visible.getextrema()):
                reason = "单色画布"
        h = hashlib.sha256(f"{width}x{height}:".encode())
        h.update(rgba.tobytes())
        return {
            "width": width,
            "height": height,
            "pixels": h.hexdigest(),
            "reason": reason,
        }


def audit(pages, images):
    """pages 为工程树的图页列表，images 按图页 UUID 索引本地预览。"""
    ids = [r["uuid"] for r in pages]
    require(
        ids
        and all(isinstance(k, str) and k.strip() for k in ids)
        and len(ids) == len(set(ids)),
        "图页编号缺失或重复",
    )
    require(not images.keys() - set(ids), "存在其他工程或未知图页")
    seen = defaultdict(list)
    records = {}
    for uid in ids:
        if uid not in images:
            records[uid] = {"reason": "缺少预览"}
            continue
        try:
            row = inspect_png(Path(images[uid]))
        except (OSError, ValueError, SyntaxError):
            row = {"reason": "损坏或不支持的图片"}
        records[uid] = row
        if not row["reason"]:
            seen[row["pixels"]].append(uid)
    for group in seen.values():
        if len(group) > 1:
            for uid in group:
                records[uid]["reason"] = "跨页画面重复，需核对"
    pending = [uid for uid, row in records.items() if row["reason"]]
    return {"previews": records, "pending": pending, "complete": not pending}


# 已在调用端校验独立会话和图页归属。每次重试都再次核对活动图页。
CAPTURE = """
const a=__CLI__.args,ctl=eda.dmt_EditorControl,fs=eda.sys_FileSystem;
if((await eda.dmt_Project.getCurrentProjectInfo())?.uuid!==a.project)throw Error("工程切换");
const tab=await ctl.openDocument(a.uuid);
if(!tab||!await ctl.activateDocument(tab)||!await ctl.waitForDocumentReady(tab,12000))throw Error("文档未就绪");
async function check(){
 const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
 if(doc?.uuid!==a.uuid||doc?.parentProjectUuid!==a.project)throw Error("图页切换");
}
await check();
const r=await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:9000});
if(!r?.ok)throw Error("原理图未落稳");
await new Promise(resolve=>setTimeout(resolve,650));
const image=await ctl.getCurrentRenderedAreaImage(tab);
await check();
if(!image?.size||await fs.existsPathInFileSystem(a.path))throw Error("无图像或输出路径已存在");
if(!await fs.saveFileToFileSystem(a.path,image))throw Error("保存失败");
await check();
return {uuid:a.uuid,size:image.size};
"""


def recapture(invoke, project, pages, images, folder, attempts=2):
    """保留首批预览，按工程树顺序仅重取待核图页。invoke 由持锁的 CLI 调用方传入。"""
    from review_copy import plain

    require(type(attempts) is int and 1 <= attempts <= 3, "重试次数超限")
    plain(folder)
    require(folder.is_dir() and not any(folder.iterdir()), "请指定新的空预览目录")
    require(isinstance(project, str) and project.strip(), "缺少工程标识")
    found = dict(images)
    result = audit(pages, found)
    for n in range(attempts):
        if result["complete"]:
            break
        for i, row in enumerate(pages, 1):
            uid = row["uuid"]
            if uid not in result["pending"]:
                continue
            path = (folder / f"page-{i:03}-{n + 1}.png").absolute()
            require(not path.exists(), "目标路径已存在")
            data = invoke(CAPTURE, project=project, uuid=uid, path=path.as_posix())
            plain(path)
            require(
                data == {"uuid": uid, "size": path.stat().st_size}, "图页预览读回不一致"
            )
            found[uid] = path
        result = audit(pages, found)
    return found, result
