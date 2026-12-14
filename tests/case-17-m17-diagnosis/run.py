"""M17 诊断分支回归，无硬件交互。"""

import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from m01 import knowledge
from m12_archive import remember
from m17 import CASE, ROOT, TREES, analyze, eco, example_state, read_json, render
from m17_sources import file_digest, measurement, photo


def run():
    state = example_state()
    case = read_json(CASE / "case.json")

    def evaluate(c, s=state):
        return analyze(s, c, CASE, "fixture")

    result = evaluate(case)
    assert result["complete"] and result["root_tags"] == ["设计硬伤"]
    assert (
        result["evidence"]["wave"]["actual"] == 1.2
        and result["evidence"]["after"]["actual"] == 3.2
    )
    assert "入口 D" in eco(result) and "未修改" in eco(result)
    assert len(result["hypotheses"]) == 4
    for k, tree in TREES.items():
        assert evaluate(dict(case, symptom=k))["tree"] == tree
    checks = []

    def reject(name, call):
        try:
            value = call()
        except ValueError:
            checks.append(name)
        else:
            assert not value["complete"] and not value["root_tags"], name
            checks.append(name)

    reject("S7 未放行", lambda: evaluate(case, dict(state, module_results={})))
    for domain in ("高压", "市电"):
        s = deepcopy(state)
        s["module_results"]["S7"]["domain"] = domain
        reject(
            domain, lambda domain=domain, s=s: evaluate(dict(case, domain=domain), s)
        )
    missing = evaluate(dict(case, engineering=None, photo=None, wave=None))
    assert len(missing["missing"]) == 3 and len(missing["options"]) == 4
    for name, k, update in [
        ("波形摘要", "wave", {"sha256": "wrong"}),
        (
            "非有限值",
            "wave",
            {"metric": "reading", "value": float("nan"), "record": "test"},
        ),
        ("其它板号", "photo", {"sample": "other"}),
        ("板照不清", "photo", {"clear": False}),
        ("板照烧痕", "photo", {"burn": "异常"}),
        ("位号不符", "photo", {"ref": "U1"}),
        ("过期版图", "engineering", {"routing": "old"}),
        ("测点错配", "wave", {"site": "U2.2"}),
        ("多项同时改动", "verification", {"single_change": False}),
        ("症状未消失", "verification", {"symptom_resolved": False}),
        (
            "工况变更",
            "verification",
            {"after": dict(case["verification"]["after"], condition="other")},
        ),
        ("复验仍越限", "verification", {"after": case["wave"]}),
        ("冲突线索", "photo", {"solder": "异常"}),
    ]:
        changed = {**case, k: {**case[k], **update}}
        reject(name, lambda changed=changed: evaluate(changed))
    reject("缺对照记录", lambda: evaluate(dict(case, verification=None)))
    for label in ("漏件", "虚焊", "引脚配置错误"):
        c = deepcopy(case)
        c["engineering"]["limits"].update(max_mm=80, max_vias=2)
        c["verification"]["cause"] = label
        if label == "漏件":
            c.update(must_fit=True, bom_ref="模拟 BOM")
            c["photo"]["presence"] = "异常"
        elif label == "虚焊":
            c["photo"]["solder"] = "异常"
        else:
            c["pin_check"]["actual"] = "GPIO"
        assert evaluate(c)["root_tags"] == [label]
    s = deepcopy(state)
    s["rigor_level"] = s["schematic"]["handoff"]["rigor_level"] = s["routing"][
        "handoff"
    ]["M08"]["rigor_level"] = "L1"
    light = evaluate(dict(case, wave=None), s)
    assert (
        light["tree"] == ["电源", "时钟", "焊接"]
        and "波形未核验" in render(light)
        and light["confidence"] == "中"
    )
    w = measurement(
        dict(
            case["wave"],
            metric="frequency",
            unit="Hz",
            threshold=0.5,
            expected=[11900000, 12100000],
        ),
        CASE,
    )
    assert w["inside"]
    # 仅测试 PNG 解码与坐标边界，不将预览图用作板照证据。
    img = ROOT / "tests/case-10-m10-enclosure/实际输出/Preview.png"
    data = dict(
        case["photo"], file=img.name, sha256=file_digest(img), roi=[0, 0, 10, 10]
    )
    assert photo(data, img.parent, "project")["size"][0] >= 10
    reject(
        "图像越界",
        lambda: photo(dict(data, roi=[0, 0, 1000000, 1]), img.parent, "project"),
    )
    with TemporaryDirectory(dir=CASE) as tmp:
        root = Path(tmp)
        archive = {"review": None, "evolution": {"issues": []}, "diagnosis": result}
        remember(root, {}, archive)
        assert not knowledge(root, "list", "knowledge")
        archive["diagnosis"] = dict(result, data_kind="project")
        archive["evolution"]["issues"].append(result["handoff"]["blacklist"])
        for _ in range(2):
            remember(root, {}, archive)
        assert all(
            len(knowledge(root, "list", k)) == 1 for k in ("knowledge", "blacklist")
        )
    return {
        "来源": "合成案例",
        "检查树": list(TREES),
        "候选数": 4,
        "模拟根因": result["root_tags"],
        "合并补件": len(missing["missing"]),
        "拦截": checks,
        "L1": light["tree"],
        "实板测量": False,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
