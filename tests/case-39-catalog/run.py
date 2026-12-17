import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from m02 import check_supply
from m02_catalog import screen


def run(p):
    header = "lcsc,mfr,package,manufacturer,stock,library_type,preferred,present,fetched_at,Min Order Qty,Attrition Qty,Assembly Process\n"
    a = "101,D-A,SOT-23,X,2,base,0,1,1700000000,5,1,SMT\n"
    b = "C102,D-A,SOT-23,Y,0,expand,1,0,1700000001,0,0,SMT\n"
    p.write_text(header + b + a + a + a.replace(",5,1,", ",10,2,"), encoding="utf-8-sig")
    out = screen(p, query="d-a", needed=4)
    assert not out["inventory_verified"]
    assert out["catalog"]["ambiguous_codes"] == 1
    items = out["items"][0]["candidates"]
    assert [v["code"] for v in items] == ["C101", "C101", "C102"]
    assert items[-1]["snapshot_moq"] is None and len(items[0]["checks"]) == 3
    assert not screen(p, query="C999")["items"][0]["candidates"]
    plan = {
        "boards": 2,
        "parts": [{"code": "C101", "mpn": "other", "quantity": 3, "package": "other"}],
    }
    row = screen(p, plan)["items"][0]
    assert row["needed"] == 6 and "型号不一致" in row["candidates"][0]["checks"]
    now = datetime.now(UTC)
    assert check_supply({"code": "C101", "supply": items[0]}, 4, now, now)
    for invalid in [
        header,
        header + a.replace(",2,base", ",NaN,base"),
        header.replace("stock", "package") + a,
    ]:
        p.write_text(invalid, encoding="utf8")
        try:
            screen(p, query="C101")
        except ValueError:
            continue
        raise AssertionError("异常列或值未拦截")
    return {
        "来源": "合成 CSV",
        "保留工艺差异": True,
        "零 MOQ 标为未知": True,
        "按板数汇总": True,
        "实时证据独立": True,
    }


if __name__ == "__main__":
    with TemporaryDirectory(dir=Path(__file__).parent) as temp:
        print(json.dumps(run(Path(temp) / "parts.csv"), ensure_ascii=False, indent=2))
