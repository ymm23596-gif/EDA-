"""验证 M04 的五种选择、自动决策、规则优先级及实线连通。"""

import io
import json
import subprocess
import sys
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import m04
import schematic_style as style


def run():
    assert style.question()["options"] == [
        "标签画法",
        "传统画法",
        "标签画法+传统画法",
        "随便",
        "其它",
    ]
    parts = [
        {"ref": r, "x": x, "y": 100, "nets": {str(i): v for i, v in enumerate(n, 1)}}
        for r, x, n in [
            ("R1", 100, ["VCC", "SIG"]),
            ("R2", 300, ["SIG", "GND"]),
            ("U1", 500, ["SIG", "OUT", "GND", None]),
        ]
    ]
    design = {"parts": parts + [{"ref": "J1", "page": 1, "nets": {"1": "OUT"}}]}
    rules = {
        "description": "仅 U1 信号用标签，其余按传统画法",
        "base": "传统画法",
        "pins": {"U1.1": "标签"},
    }
    log = io.StringIO()
    with redirect_stderr(log):
        plans = [style.plan(design, i, rules if i == "E" else None) for i in "ABCDE"]
        assert all(style.plan(design, i) == plans[3] for i in ("我不知道", "我不清楚"))
        assert style.plan({"parts": parts[:2]}, "随便")["style"] == "传统画法"
    assert log.getvalue().count("成品可能不理想") == 4
    assert plans[2]["pins"] == plans[3]["pins"]
    assert plans[1]["pins"]["U1"]["2"]["cross"]
    assert all(p["pins"]["U1"]["4"]["mode"] == "NC" for p in plans)
    overrides = {
        "pins": {"U1.1": "标签"},
        "nets": {"SIG": "实线"},
        "refs": {"R2": "标签"},
    }
    m = style.plan(design, "C", overrides)["pins"]
    assert [m[r][n]["mode"] for r, n in [("U1", "1"), ("R2", "1"), ("R2", "2")]] == [
        "标签",
        "实线",
        "标签",
    ]
    for reply, cfg in [
        ("", None),
        ("其它", None),
        ("C", {"nets": {"XX": "标签"}}),
        ("C", {"pins": {"U1.1": "电源符号"}}),
    ]:
        try:
            style.plan(design, reply, cfg)
        except ValueError:
            pass
        else:
            raise AssertionError("未选择或规则有误时不得动笔")
    manual = {"review_ready": True, "handoff": {}, "proposal_id": "id"}
    with patch.object(m04, "assess", return_value=manual):
        result = m04.evaluate(
            {"manual_review": manual, "selection": {"confirmed_id": "id"}},
            {"data_kind": "project"},
            {},
            {"data_kind": "project", "proposal_id": "id"},
            None,
        )
        assert not result["review_ready"] and result["options"] == list(style.STYLES)
    page = {
        "components": [
            {
                "ref": r,
                "parameter_visible": True,
                "pins": {"1": {"point": [x, 0], "net": "SIG"}},
            }
            for r, x in [("R1", 0), ("R2", 20)]
        ],
        "wires": [
            {"net": "SIG", "points": [[0, 0], [10, 0]]},
            {"net": "SIG", "points": [[10, 0], [20, 0]]},
        ],
        "labels": [],
    }

    def verify(c):
        issues = []
        style.verify_page(page, style.plan({"pages": [page]}, c), issues, m04.touches)
        return issues

    assert not verify("B") and verify("A")
    page["wires"][1]["points"][0] = [15, 0]
    page["labels"] = [{"net": "SIG", "anchor": [x, 0]} for x in [10, 15]]
    assert verify("B") and not verify("A")
    subprocess.run(
        ["node", str(Path(__file__).with_name("native.cjs"))],
        input=json.dumps({"parts": parts, "plans": plans}).encode(),
        check=True,
        timeout=10,
    )
    return {
        "五项选择": True,
        "逐题委托": True,
        "画前拦截": True,
        "规则优先级": True,
        "断线识别": True,
        "模拟原生绘图和回滚": True,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
