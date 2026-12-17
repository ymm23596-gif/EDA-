import io, json, sys
from tempfile import TemporaryDirectory
from pathlib import Path
from zipfile import ZipFile

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
import assembly, m11


def run(tmp):
    blocked = []

    def reject(label, call):
        try:
            call()
        except ValueError:
            blocked.append(label)
        else:
            raise AssertionError(label)

    state = m11.fixture()
    req = m11.read_json(m11.CASE / "request.json")
    data = {
        "bom": b"Ref,Value,Footprint,DNP\nR1,10k,0603,\nC1,10n,0402,yes\nJ1,PORT,HDR,\n",
        "position": b"Ref,X,Y,Side,Rotation,Footprint\nR1,4,8,Top,90,0402\nC1,1,2,Bottom,0,0402\nU1,2,3,Top,0,QFN\n",
    }
    calls = []

    def fetch(key):
        calls.append(key)
        return data[key]

    def export(*extra):
        calls.clear()
        m = m11.publish(
            state,
            dict(req, selections=["position", "bom", *extra]),
            tmp,
            "fixture",
            fetch,
            lambda: None,
            req["fixture_timestamp"],
        )
        assert calls == ["bom", "position"]
        return m

    first = export()
    assert len(first["files"]) == 2 and "assembly_map" not in first
    pending = first["assembly_review"]["pending"]
    assert {x["ref"] for x in pending} == {"J1", "R1", "U1", "C1"}
    assert export() == first
    before = assembly.read_release(ROOT / first["folder"])
    data["position"] = data["position"].replace(b"90,0402", b"90,0603")
    second = export()
    assert second["release_id"] != first["release_id"]
    folder = ROOT / second["folder"]
    after = assembly.read_release(folder)
    delta = assembly.review(after, before)["changes"]
    assert (
        len(delta) == 1 and delta[0]["fields"] == ["表间核对"] and delta[0]["priority"] == "优先复核"
    )

    def recheck():
        m11.jsonfile(folder / "Manifest.json", second)
        m11.verify(folder, second, state)

    second["assembly_review"]["pending"] = []
    reject("清空待核清单", recheck)
    second.pop("assembly_review")
    reject("漏登记核对结果", recheck)
    third = export("assembly_map", "report")
    folder = ROOT / third["folder"]
    html = next(folder.glob("*AssemblyMap.html"))
    assert "3 个待复核" in next(folder.glob("*Report.md")).read_text("utf8")
    html.write_bytes(html.read_bytes() + b"<style>body{display:none}</style>")
    row = next(f for f in third["files"] if f["name"] == html.name)
    row.update(bytes=html.stat().st_size, sha256=assembly.sha(html.read_bytes()))
    m11.jsonfile(folder / "Manifest.json", third)
    reject("重算摘要后隐藏页面", lambda: m11.verify(folder, third, state))

    g = b"%FSLAX45Y45*%\n%MOMM*%\nM02*"
    d = b"M48\nMETRIC,TZ\n%\nM30\n"

    def check(*entries):
        stream = io.BytesIO()
        with ZipFile(stream, "w") as z:
            for k, v in entries:
                z.writestr(k, v)
        return m11.checked_data("gerber", stream.getvalue())

    check(("Top.gtl", g), ("Drill.drl", d))
    reject("单文件混入两种格式", lambda: check(("mix.gtl", d + g)))
    reject("大小写重名", lambda: check(("Top.gtl", g), ("top.gtl", g), ("Hole.drl", d)))
    reject("注释冒充钻孔", lambda: check(("Top.gtl", g), ("Note.txt", b";M48 METRIC M30")))
    return {
        "来源": "合成装配表与制造包",
        "仅选两表的导出文件数": len(first["files"]),
        "首次待核": len(pending),
        "修正后待核": len(third["assembly_review"]["pending"]),
        "单次取数": calls,
        "拦截": blocked,
    }


if __name__ == "__main__":
    with TemporaryDirectory(dir=CASE) as tmp:
        print(json.dumps(run(Path(tmp)), ensure_ascii=False))
