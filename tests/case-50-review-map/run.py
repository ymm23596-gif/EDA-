"""差异证据与离线交互图的输入安全测试。"""

import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import runpy

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
import native_checks as nc
from review_html import payload, save


def main():
    helpers = runpy.run_path(str(CASE.parent / "case-47-native-evidence/run.py"))
    capture, analyze = helpers["capture"], helpers["analyze"]
    old = analyze()
    rows = capture()
    rows.pop(next(i for i, (k, _, _) in enumerate(rows) if k == "PAD_NET"))
    new = analyze(rows)
    changes = nc.board_delta(old, new)
    assert list(changes) == ["pad_counts"] and changes["pad_counts"][0]["ref"] == "J-1"
    assert old["pins"] == new["pins"]
    rows = capture()
    for k, uid, b in rows:
        if k == "LAYER_PHYS" and uid[-1] == 361:
            b["material"] = "Changed"
    assert analyze(rows)["issues"]["layer_differences"] == [361]
    rows = capture()
    rows.extend(
        [
            ("LINE", "art", dict(layerId=3, netName="", width=1)),
            ("STRING", "s", dict(layerId=3, text="TX", x=0, y=0, angle=0, mirror=False)),
        ]
    )
    assert list(nc.board_delta(old, analyze(rows))) == ["silk"]
    for k, uid, b in rows:
        if k == "LINE" and uid == "l":
            b["netName"] = ""
        if k == "COMPONENT":
            b["attrs"] = {"Name": "10k"}
    edited = analyze(rows)
    assert edited["issues"]["unknown_routes"] == [""]
    assert len(nc.board_delta(old, edited)["models"]) == 2
    changed = deepcopy(old)
    changed["routes"]["GND"]["lines"][0][5] = 10
    assert list(nc.board_delta(old, changed)) == ["routes"]
    bad = "</script><img src=x onerror=alert(1)>"
    data = payload(bad, {"clear": True, "scope": "本地模拟"}, new, changes)
    with TemporaryDirectory(dir=CASE) as folder:
        root = Path(folder)
        save(root, 1, data)
        page = (root / "Board-01.html").read_text("utf8")
        embedded = page.split('id="data">')[1].split("</script>")[0]
        assert bad not in page and json.loads(embedded) == json.loads(
            (root / "Board-01.json").read_text("utf8")
        )
        assert "innerHTML" not in page and "default-src 'none'" in page and "fetch(" not in page
        try:
            save(root, 1, data)
        except FileExistsError:
            pass
        else:
            raise AssertionError("覆盖旧报告")
    return {
        "来源": "合成板级读回与离线页面",
        "独立识别": ["同脚少一处焊盘", "介质变化", "丝印变化", "空网铜线", "阻值变化", "线宽变化"],
        "HTML内嵌数据等于JSON": True,
        "危险文本转义": True,
        "禁止覆盖": True,
    }


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False))
