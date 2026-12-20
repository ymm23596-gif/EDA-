"""按本批导出内容检查重复发布，只用合成文件与模拟 Git。"""

import io
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
import m11
import m11_git


def zip_bytes(layer):
    stream = io.BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr(layer, b"%FSLAX45Y45*%\n%MOMM*%\nM02*")
        z.writestr("Drill.drl", b"M48\nMETRIC,TZ\n%\nM30\n")
    return stream.getvalue()


def run(tmp):
    req = m11.read_json(m11.CASE / "request.json")
    state = m11.fixture()
    fixture = {
        "bom": [b"Ref,Value,Footprint\nR1,10k,0603\n", b"Ref,Value,Footprint\nR1,20k,0603\n"],
        "position": [
            b"Ref,X,Y,Side,Rotation,Footprint\nR1,4,8,Top,90,0603\n",
            b"Ref,X,Y,Side,Rotation,Footprint\nR1,5,8,Top,90,0603\n",
        ],
        "gerber": [zip_bytes("Top.gtl"), zip_bytes("Bottom.gbl")],
        "assembly": [b"%PDF-1.4\nA\n%%EOF", b"%PDF-1.4\nB\n%%EOF"],
    }
    data = {k: v[0] for k, v in fixture.items()}

    def export(keys):
        fetched = []

        def fetch(k):
            fetched.append(k)
            return data[k]

        m = m11.publish(
            state,
            dict(req, selections=keys, manual={"enabled": False}),
            tmp,
            "fixture",
            fetch,
            lambda: None,
            req["fixture_timestamp"],
        )
        assert sorted(fetched) == sorted(keys)
        return m

    assert not export([])["files"]
    groups = [[k] for k in fixture] + [["bom", "gerber"], ["position", "bom", "gerber"]]
    for keys in groups:
        a = export(keys)
        assert export(keys) == a
        k = keys[-1]
        data[k] = fixture[k][1]
        b = export(keys)
        assert a["release_id"] != b["release_id"] and a["folder"] != b["folder"]
        m11.verify(m11.ROOT / a["folder"], a, state)
        data[k] = fixture[k][0]
        assert export(keys) == a
    # 即便同时改写缓存包的文件与清单摘要，也不能冒充这一批。
    saved = export(["bom"])
    folder = m11.ROOT / saved["folder"]
    row = saved["files"][0]
    path = folder / row["name"]
    path.write_bytes(m11.checked_data("bom", fixture["bom"][1]))
    row.update(bytes=path.stat().st_size, sha256=m11.file_digest(path))
    m11.jsonfile(folder / "Manifest.json", saved)
    try:
        export(["bom"])
    except ValueError as exc:
        assert "缓存文件" in str(exc)
    else:
        raise AssertionError("缓存与当前取数不一致")
    data["assembly"] = b"broken"
    try:
        export(["assembly"])
    except ValueError:
        pass
    else:
        raise AssertionError("非法新文件复用了旧包")

    target = "https://github.com/example/fixture"
    ssh = "git@github.com:example/fixture.git"
    extra = "git@github.com:example/mirror.git"
    with patch.object(m11_git, "git", side_effect=[ssh, target]):
        assert m11_git.check_origin(target) == ssh
    rejected = 0
    for urls in (
        (ssh + "\n" + extra, ssh),
        (ssh + "\n" + ssh, ssh),
        (ssh, extra),
        (ssh, ssh + "\n" + extra),
        ("", ssh),
        (extra, ssh),
        (ssh, ""),
    ):
        with patch.object(m11_git, "git", side_effect=urls):
            try:
                m11_git.check_origin(target)
            except ValueError:
                rejected += 1
            else:
                raise AssertionError(urls)
    return {
        "来源": "合成文件与模拟远端",
        "同版重复导出对照组": len(groups),
        "每次只取勾选项一次": True,
        "无效新文件拒绝复用": True,
        "缓存及清单同时改写": "已拦截",
        "拒绝异常地址组": rejected,
    }


if __name__ == "__main__":
    with TemporaryDirectory(dir=CASE) as tmp:
        print(json.dumps(run(Path(tmp)), ensure_ascii=False))
