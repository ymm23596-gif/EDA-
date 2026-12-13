"""独立生成三种结构，并逐格式读回。临时文件仅在案例目录中。"""

import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from m10 import ROOT, build, eligible, file_digest, read_json
from m10_model import design


def rejects(fn, reason):
    try:
        fn()
    except (ValueError, OSError) as exc:
        assert reason in str(exc), (reason, exc)
        return
    raise AssertionError(reason)


def main():
    review = read_json(CASE.parent / "case-09-m09-drc/实际输出/结果.json")["fixture"]
    r = read_json(CASE / "request.json")
    assert eligible(review)
    blocked = {}
    for field, value in [
        ("review_ready", False),
        ("issues", ["待处理"]),
        ("drc_count", 1),
        ("rounds", [[1]]),
        ("erc", {"violations": ["error"], "warnings": []}),
        ("erc", {"violations": [], "warnings": ["warn"]}),
        ("checks", {"1.1": {"status": "pending"}}),
        ("confirmation", None),
        ("handoff", None),
    ]:
        result = build(dict(review, **{field: value}), None, CASE)
        assert not result["files"] and "question" not in result
        blocked[field + ("-warning" if field == "erc" and value["warnings"] else "")] = result["status"]
    offer = build(review, None, CASE)
    assert offer["question"] == review["handoff"]["M10"]["question"]
    with TemporaryDirectory(dir=CASE) as temp:
        parent = Path(temp)
        for choice, formats, expected in [
            ("不需要", [], "已跳过"),
            ("其它", [], "等待自定义固定方式及尺寸"),
            ("卡扣", [], "等待导出格式选择"),
        ]:
            assert build(review, dict(r, choice=choice, formats=formats), parent)["status"] == expected
        rejects(lambda: build(review, dict(r, pcb_uuid="old"), parent), "身份")
        rejects(lambda: build(review, dict(r, formats=["obj"]), parent), "格式")
        assert not list(parent.iterdir())
        saved = {}
        for choice in ["卡扣", "螺丝柱", "滑轨"]:
            result = build(review, dict(r, choice=choice), parent)
            assert result["complete"] and len(result["files"]) == 6
            assert all(
                (ROOT / f["path"]).is_file()
                and f["name"].isascii()
                and file_digest(ROOT / f["path"]) == f["sha256"]
                for f in result["files"]
            )
            saved[choice] = result["volumes_mm3"]
        assert len({str(v) for v in saved.values()}) == 3
        one = dict(r, formats=["3mf"])
        only = build(review, one, parent)
        assert len(only["files"]) == 2 and all(f["name"].endswith(".3mf") for f in only["files"])
        assert build(review, one, parent) == only
        (ROOT / only["files"][0]["path"]).write_bytes(b"modified fixture")
        rejects(lambda: build(review, one, parent), "发生变化")
        dirs = set(parent.iterdir())
        with patch("m10_export.export", side_effect=OSError("模拟写入失败")):
            rejects(lambda: build(review, dict(r, formats=["step"]), parent), "模拟写入失败")
        assert dirs == set(parent.iterdir())
    checks = []
    for label, group, key, field, value, reason in [
        (
            "侧孔越界",
            "parts",
            "J1",
            "opening",
            {"face": "edge", "xy": [0, 22], "width_mm": 9, "height_mm": 4, "center_z_mm": 100},
            "侧孔高度",
        ),
        ("顶孔定位错误", "parts", "D1", "opening", {"xy": [0, 0]}, "开孔定位"),
        ("缺少散热通道", "parts", "U1", "body", [22, 12, 23, 13], "散热孔"),
        ("器件与支柱干涉", "parts", "C1", "body", [4, 4, 6, 6], "干涉"),
        ("盖板图案覆盖按键", "silkscreen", None, "mark", [[49, 25, 51, 27]], "冲突"),
    ]:
        model = deepcopy(r["model"])
        target = model[group] if key is None else model[group][key]
        target[field] = value
        rejects(lambda model=model: design(model, "snap"), reason)
        checks.append(label)
    retained = build(review, r, CASE / "实际输出")
    assert retained["volumes_mm3"] == saved["卡扣"]
    assert retained["model"]["openings"] == ["J1", "D1", "SW1"]
    assert retained["model"]["vents"] == [{"ref": "U1", "slots": 5}]
    return {
        "fixture": retained,
        "alternatives_mm3": saved,
        "gate_tests": blocked,
        "geometry_tests": checks,
    }


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2, allow_nan=False))
