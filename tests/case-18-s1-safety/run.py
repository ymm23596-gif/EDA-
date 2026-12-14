"""合成条件回归。所有临时凭据均在隔离目录，未连接仪器。"""

import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import s1
from s1 import CASE, assess, guard, key, triggers, verify_release


def run():
    p = json.loads((CASE / "safety.json").read_text(encoding="utf8"))
    assert not triggers({"rigor_level": "L2"})
    for flag in s1.FLAGS:
        assert flag in triggers({"requirements_baseline": [{flag: True}]})
    assert triggers({"rigor_level": "L3"}) == ["L3"]
    assert triggers({"requirements_baseline": ["市电输入"]}) == ["mains"]
    assert triggers({}, {"nets": {"BUS": {"high_voltage": True}}}) == ["high_voltage"]
    good = assess(p, 11)
    assert good["design_ready"] and not good["certified"] and good["lab"] == "未验证"
    assert good["rules_mm"]["P4"] == {"air": 4, "surface": 6.4, "solid": 0.5}
    rejected = []

    def reject(name, call):
        try:
            r = call()
        except ValueError:
            pass
        else:
            assert r and not r["design_ready"], name
        rejected.append(name)

    for path, v in [
        ("pairs.4.rule_mm.surface", 6),
        ("pairs.4.rule_mm.air", 3),
        ("pairs.4.actual_mm.solid", 0.3),
        ("pairs.4.required_mm.air", 5),
        ("pairs.4.voltage_v", 601),
        ("pairs.4.table_ref", ""),
        ("pairs.4.actual_mm.air", float("nan")),
        ("pairs.7.actual_mm.air", 7.99),
        ("barrier.width_mm", 5.99),
        ("barrier.keepout_mm", 1.9),
        ("barrier.tracks", ["T1"]),
        ("barrier.copper", ["GND"]),
        ("barrier.nonisolated_parts", ["R1"]),
        ("barrier.overlap", True),
        ("barrier.slots.0.width_mm", 0.9),
        ("barrier.slots.0.edge_mm", 1.99),
        ("barrier.slots.0.intact", False),
        ("pe.width_mm", 2.9),
        ("pe.single_point", False),
        ("pe.separate", False),
        ("pe.bond", "未知"),
        ("parts.0.near_input", False),
        ("parts.0.legend", "FUSE"),
        ("parts.1.verified", False),
        ("parts.2.class", "Y2"),
        ("parts.2.impulse_kv", 7.99),
        ("parts.3.certificate", ""),
        ("parts.4.vac", 4999),
        ("primary_caps.0.v_at_2s", 61),
        ("warnings.bottom", "高压"),
        ("v0_or_better", False),
        ("drc.errors", 1),
        ("standard", "未指定"),
    ]:
        q = deepcopy(p)
        obj = q
        *steps, last = path.split(".")
        for step in steps:
            obj = obj[int(step) if step.isdigit() else step]
        obj[last] = v
        reject(path, lambda q=q: assess(q, 11))
    lab = {
        "kind": "实测",
        "facility": "仅测试",
        "instrument": "模拟",
        "report": "模拟",
        "sample": "模拟",
        "vac": 3000,
        "seconds": 60,
        "vdc": 500,
        "megohm": 101,
        "pe_ohm": 0.1,
    }
    reject("模拟冒充送检", lambda: assess(dict(p, lab=lab), 11))
    for field, value in [
        ("megohm", 100),
        ("vac", 2999),
        ("seconds", 59),
        ("pe_ohm", 0.101),
        ("vdc", 499),
    ]:
        reject(
            field,
            lambda field=field, value=value: assess(
                dict(p, data_kind="project", lab={**lab, field: value}), 11
            ),
        )
    with TemporaryDirectory(dir=CASE) as tmp, patch.object(s1, "ROOT", Path(tmp)):
        root = Path(tmp)
        file = root / "projects/test.json"
        file.parent.mkdir()
        nets = {
            n: {"high_voltage": n == "L"} for pair in p["pairs"] for n in pair["nets"]
        }
        parts = {c["ref"]: "TEST" for c in p["parts"]}
        inputs = {i: {"number": i} for i in range(4, 12)}
        inputs[4].update(nets=nets, pages=[{"components": [{"ref": n} for n in parts]}])
        inputs[5]["rules"] = {"K18": {"L": "模拟安规类"}}
        inputs[9]["high_voltage"] = True
        q = dict(
            p,
            data_kind="project",
            baseline=key(["REQ1"]),
            inputs={f"M{i:02}": key(x) for i, x in inputs.items()},
        )
        file.write_text(json.dumps(q), encoding="utf8")
        state = {
            "rigor_level": "L3",
            "requirements_baseline": ["REQ1"],
            "safety_scope": q["scope"],
            "schematic": {"handoff": {"networks": nets, "packages": parts}},
        }
        reject("漏登记", lambda: guard(state, 4, inputs[4]))
        state["s1"] = {"file": "projects/test.json", "digest": key(q)}
        for i, record in inputs.items():
            assert guard(state, i, record)["design_ready"]
        manifest = {"S1": guard(state, 11, inputs[11])}
        verify_release(state, manifest)
        reject("改动输入", lambda: guard(state, 7, {}))
        file.write_text(json.dumps(dict(q, working_v=400)), encoding="utf8")
        reject("旧发布", lambda: verify_release(state, manifest))
    return {
        "来源": "合成条件",
        "阶段": list(range(4, 12)),
        "拒绝项": rejected,
        "预检": good,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
