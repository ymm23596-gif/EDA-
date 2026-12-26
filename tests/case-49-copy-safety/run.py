"""不打开客户端，在临时目录验证窗口与文件归属。"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
import client_audit as ca
from checkup import copy_inputs
from review_copy import inventory, working_copy
from review_html import prepare


def run(root):
    failures = []
    relative = Path("sample.eprj3")
    assert not ca.bound({"path": str(relative)}, relative.resolve())
    assert ca.bound({"path": str(relative.resolve())}, relative.resolve())

    def reject(name, action):
        try:
            action()
        except (ValueError, FileExistsError):
            failures.append(name)
        else:
            raise AssertionError(name)

    source = root / ".local/fixture/board.eprj3"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"offline test")
    companion = source.parent / "pcb/p.epcb2"
    companion.parent.mkdir()
    companion.write_bytes(b"pcb fixture")
    before = inventory(source.parent)
    with working_copy(root, source) as p:
        assert p != source and p.read_bytes() == source.read_bytes()
        assert (p.parent / "pcb/p.epcb2").read_bytes() == companion.read_bytes()
        p.write_bytes(b"copy changed")
    assert not p.exists() and before == inventory(source.parent)

    def use(p):
        with working_copy(root, p) as tmp:
            raise AssertionError(tmp)

    outside = root / "projects/mock.eprj3"
    outside.parent.mkdir()
    outside.touch()
    reject("原工程目录", lambda: use(outside))
    second = source.with_name("another.eprj2")
    second.touch()
    reject("多工程目录", lambda: use(source))
    second.unlink()
    reject("越界报告", lambda: prepare(root, root / "projects/test"))
    report = prepare(root, root / ".local/result")
    reject("已有输出", lambda: prepare(root, report))
    existing = dict(
        sessionId="user", status="alive", origin="user", path=str(outside), headless=False
    )
    own = dict(sessionId="cli", status="alive", origin="cli", path=str(source), headless=True)

    def borrow():
        with ca.isolated(source):
            raise AssertionError("不应获得会话")

    def change():
        with ca.isolated(source):
            pass

    with patch.object(ca.m01, "ROOT", root):
        with patch.object(ca, "cli", return_value=[existing, existing]):
            reject("重复会话标识", ca.active)
        with patch.object(
            ca, "cli", side_effect=[[existing], "cli", [dict(own, origin="user")]]
        ) as cmd:
            reject("用户窗口", borrow)
            assert all(x.args[:2] != ("session", "close") for x in cmd.call_args_list)
        with patch.object(
            ca, "cli", side_effect=[[existing], "cli", [own], [dict(own, path=str(outside))]]
        ) as cmd:
            reject("会话路径漂移", change)
            assert all(x.args[:2] != ("session", "close") for x in cmd.call_args_list)

    # 隔离回归只携带程序与指定材料，工程、导出和本机设置保持在外。
    for filename in (
        "src/tool.py",
        "tests/case-a/run.py",
        "modules/M01.md",
        "exports/file.zip",
        ".eda-master/local/private.txt",
        ".git/config",
    ):
        entry = root / filename
        entry.parent.mkdir(exist_ok=True, parents=True)
        entry.write_text("test", encoding="utf8")
    isolated = root / ".local/test-isolation"
    copy_inputs(root, isolated)
    assert (isolated / "src/tool.py").is_file() and (isolated / "tests/case-a/run.py").is_file()
    assert all(
        not list((isolated / d).iterdir()) for d in ("projects", "exports", ".eda-master/local")
    )
    assert not (isolated / ".git").exists() and not (isolated / ".local/fixture").exists()

    def race():
        with working_copy(root, source):
            companion.write_bytes(b"changed input")

    reject("检查中输入变动", race)
    return {
        "来源": "合成临时文件与模拟会话",
        "目录隔离": True,
        "回归从空工程目录启动": True,
        "输入校验": True,
        "拦截": failures,
    }


if __name__ == "__main__":
    with TemporaryDirectory(dir=CASE) as t:
        print(json.dumps(run(Path(t)), ensure_ascii=False))
