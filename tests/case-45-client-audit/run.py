import io
import json
import sys
from pathlib import Path
from unittest.mock import patch
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import client_audit as ca
import m11_exports as ex


def run():
    blocked = []

    def reject(label, action):
        try:
            action()
        except ValueError:
            blocked.append(label)
        else:
            raise AssertionError(label)

    doc = dict(
        id="p",
        pages=[dict(uuid="s", parentSchematicUuid="sch")],
        boards=[dict(uuid="b", parentProjectUuid="p")],
    )
    with (
        patch.object(ca, "invoke", side_effect=[None, {}, doc, dict(doc, boards=doc["boards"] * 2)]),
        patch.object(ca.time, "sleep"),
    ):
        assert ca.tree("test") == doc
        reject("多板", lambda: ca.tree("test"))
    user = dict(origin="user", headless=False, status="alive", sessionId="a", path=None)
    sessions = [user]
    closed = []
    path = ROOT / ".local/sample.eprj3"

    def cli(*args):
        if args[:2] == ("session", "list"):
            return sessions
        if args[0] == "open":
            sessions.append(dict(user, origin="cli", sessionId="b", headless=True, path=str(path)))
            return "b"
        assert args[3] == "b"
        closed.append(sessions.pop()["sessionId"])

    def simulate():
        with ca.isolated(path):
            raise ValueError("故障模拟")

    with (
        patch.object(ca, "cli", cli),
        patch.object(Path, "resolve", lambda self, **kwargs: self),
        patch.object(Path, "is_file", return_value=True),
    ):
        reject("异常退出", simulate)
        assert closed == ["b"] and sessions == [user]
        user["path"] = str(path)
        reject("已打开", simulate)
        assert closed == ["b"]
    page_names = ["顶面自动位号图", "BOM", "装配图顶层", "装配图底层", "钻孔图"]

    def pdf(outline):
        writer = PdfWriter()
        for i, name in enumerate(page_names):
            writer.add_blank_page(width=100 + i, height=150)
            if outline:
                writer.add_outline_item(name, i)
        stream = io.BytesIO()
        writer.write(stream)
        return stream.getvalue()

    names = ex.assembly_selection(
        [dict(name=n, checked=n in page_names[2:4]) for n in reversed(page_names)]
    )
    res = PdfReader(io.BytesIO(ex.selected_pdf(pdf(True), names)))
    assert [p.mediabox.width for p in res.pages] == [103, 102]
    assert [x.title for x in res.outline] == names
    reject("无书签", lambda: ex.selected_pdf(pdf(False), names))
    reject("缺页", lambda: ex.selected_pdf(pdf(True), ["unknown"]))
    reject("未勾选", lambda: ex.assembly_selection([dict(name="BOM", checked=False)]))
    return {
        "来源": "模拟会话与合成 PDF",
        "拦截": blocked,
        "关闭测试会话": len(closed),
        "装配页数": len(res.pages),
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
