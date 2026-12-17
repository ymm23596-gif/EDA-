import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
import assembly as a
import m11
from assembly_view import render


def run(tmp):
    def load(rev):
        return a.with_nets(
            a.read_pair(
                (CASE / (rev + "-bom.csv")).read_bytes(), (CASE / (rev + "-cpl.csv")).read_bytes()
            ),
            (CASE / (rev + "-pins.json")).read_bytes(),
        )

    base = load("before")
    new = load("after")
    report = a.review(new, base)
    changes = {d["ref"]: d["fields"] for d in report["changes"]}
    assert "R1" not in changes and "板面" in changes["LED1"] and "引脚 1" in changes["LED1"]
    assert changes["C1"] == ["移除"] and changes["C2"] == ["新增"]
    assert "料号" in changes["R2"] and "坐标" in changes["R2"]
    assert "旋转" in changes["U1"] and not report["pending"]
    html = render(new, report, "合成案例 · 指示板改版")
    assert (CASE / "实际输出/Assembly.html").read_bytes().replace(b"\r\n", b"\n") == html
    raw = (CASE / "ibom.json").read_bytes()
    obj = a.read_ibom(raw)
    assert obj["rows"]["u1"]["side"] == "B"
    bom = b"Designator,Quantity,Value\nR1,1,</script>\n"
    pos = b"Designator,X(mm),Y(mm),Side,Rotation\nR1,10,8,Top,0\n"
    assert b'"value":"</script>' not in a.release_map(bom, pos, "sample")[0]
    assert len(a.review(a.read_pair(bom, pos.replace(b"R1", b"R3")))["pending"]) == 2
    blocked = []

    def reject(name, fn):
        try:
            fn()
        except ValueError:
            blocked.append(name)
        else:
            raise AssertionError(name)

    reject("位号数", lambda: a.read_pair(bom.replace(b",1,", b",2,"), pos))
    reject("位号重复", lambda: a.read_pair(bom + b"r1,1,other\n", pos))
    reject("单位", lambda: a.read_pair(bom, pos.replace(b"10", b"10mil")))
    reject("非有限值", lambda: a.read_pair(bom, pos.replace(b"10", b"NaN")))
    reject("缺少一版网表", lambda: a.review(new, a.read_pair(bom, pos)))
    reject("负容差", lambda: a.review(new, base, xy=-1))
    reject("iBOM 板面", lambda: a.read_ibom(raw.replace(b'"B"', b'"F"', 1)))
    req = m11.read_json(m11.CASE / "request.json")
    state = m11.fixture()
    calls = []

    def fetch(k):
        calls.append(k)
        return {"position": pos, "bom": bom}[k]

    def export(keys):
        return m11.publish(
            state,
            dict(req, selections=keys),
            tmp,
            "fixture",
            fetch,
            lambda: None,
            req["fixture_timestamp"],
        )

    reject("未选择输入", lambda: export(["assembly_map"]))
    keys = ["assembly_map", "position", "bom"]
    out = export(keys)
    assert calls == ["bom", "position"] and len(out["files"]) == 3
    original = deepcopy(out)
    path = ROOT / out["folder"]
    previous = a.read_release(path)
    assert not a.review(a.read_release(path), previous)["changes"]
    mixed = deepcopy(previous)
    mixed["identity"]["pcb_uuid"] = "other"
    reject("跨板混用", lambda: a.review(mixed, previous))
    mixed = deepcopy(previous)
    mixed["identity"]["variant"] = "other"
    reject("跨变体混用", lambda: a.review(mixed, previous))
    file = next(path.glob("*Position.csv"))
    raw = file.read_bytes()
    file.write_bytes(raw + b" ")
    reject("清单与坐标不符", lambda: a.read_release(path))
    file.write_bytes(raw)
    f = next(path.glob("*AssemblyMap.html"))
    f.write_bytes(f.read_bytes().replace(b'"x":10.0', b'"x":20.0'))
    row = next(i for i in out["files"] if i["name"] == f.name)
    row["sha256"] = a.sha(f.read_bytes())
    m11.jsonfile(path / "Manifest.json", out)
    reject("重算哈希后图内坐标篡改", lambda: m11.verify(path, out, state))
    pos = pos.replace(b"10", b"15")
    updated = export(keys)
    assert original["release_id"] != updated["release_id"]
    assert a.review(a.read_release(ROOT / updated["folder"]), previous)["changes"][0]["fields"] == [
        "坐标"
    ]
    return {"来源": "合成装配与受控网表摘录", "差异": changes, "同批取数": True, "拦截": blocked}


if __name__ == "__main__":
    with TemporaryDirectory(dir=CASE) as tmp:
        print(json.dumps(run(Path(tmp)), ensure_ascii=False, indent=2))
