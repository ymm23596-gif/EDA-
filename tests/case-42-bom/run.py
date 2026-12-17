import sys, json
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from m02_catalog import screen_bom
from m11_exports import checked_data
from m18_facts import bom_rows
from parts_table import read_bom


def run():
    text = (CASE / "bom.csv").read_text("utf8")
    normalized = checked_data("bom", text.encode())
    for enc in ["utf-8-sig", "utf16", "gb18030", "utf-16-be"]:
        raw = (b"\xfe\xff" if enc == "utf-16-be" else b"") + text.encode(enc)
        assert checked_data("bom", raw) == normalized
        assert list(bom_rows(normalized)) == list(bom_rows(raw))
        assert read_bom(raw) == read_bom(normalized)
    result = screen_bom(CASE / "parts.csv", normalized, 20)
    assert result["inventory_verified"] is False
    assert result["summary"] == dict(
        total_refs=9, grouped_refs=6, grouped_units=120, codes=3, excluded=1, pending=2
    )
    assert result["excluded"] == ["R4"] and [p["ref"] for p in result["pending"]] == ["R5", "J1"]
    a, b, c = result["items"]
    assert a["refs"] == ["R1", "R2", "R3"] and a["needed"] == 60
    assert [i["minimum_estimate"] for i in a["candidates"]] == [62, 80]
    gaps = [i["shortfall_lower_bound"] for i in a["candidates"]]
    assert gaps == [2, 15] and a["candidates"][0]["checks"][-1] == "计入损耗后快照库存不足"
    assert b["checks"] == ["同料号封装冲突", "同料号标称值冲突"]
    assert b["candidates"][0]["snapshot_moq"] is None and not c["candidates"]
    bad = [
        "",
        'Ref,Quantity\n"R1,1',
        "Ref,ref\nR1,R2",
        "Ref,位号\nR1,R2",
        "Ref,Qty,Quantity\nR1,1,2",
        "Ref,LCSC,料号\nR1,C1,C2",
        "Ref,Qty\nR1,1\nr1,1",
    ]
    for data in bad:
        try:
            read_bom(data.encode())
        except ValueError:
            continue
        raise AssertionError(data)
    return {
        "来源": "合成 BOM 与快照",
        "板数": 20,
        "位号核对": result["summary"],
        "C101净用量": a["needed"],
        "各工艺缺口下界": gaps,
        "编码一致": 4,
        "异常表格拦截": len(bad),
        "实时库存核验": False,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
