"""合成历史 PCB 网表、受限移植、独立模拟回归和证据失效测试。"""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
import m09
import m11
import s10
import s13
from m02 import read_json
from m10 import digest, file_digest
from s13_source import READ


def capture_test():
    rows = read_json(CASE / "Snapshot.json")["rows"]
    stub = """
const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
const __CLI__={args:{project:'Sim-Old',pcb:'Board1'}};
const eda={
 dmt_Project:{getCurrentProjectInfo:async()=>({uuid:'Sim-Old'})},
 dmt_Pcb:{getCurrentPcbInfo:async()=>({uuid:'Board1'})},
 pcb_PrimitiveComponent:{getAll:async()=>rows.map(r=>({
  getState_Designator:()=>r.ref,getState_SupplierId:()=>r.code,getState_Footprint:()=>({uuid:r.footprint}),
  getAllPins:async()=>r.pads.map(([number,n])=>({getState_PadNumber:()=>number,getState_Net:()=>n}))
 }))}
};
"""
    program = stub + "(async()=>{" + READ + "})().then(v=>console.log(JSON.stringify(v)))"
    actual = subprocess.check_output(
        ["node", "-e", program], input=json.dumps(rows), encoding="utf8", timeout=10
    )
    assert json.loads(actual) == rows


def exercise(req, move, host, folder):
    # M09 的模拟几何来自案例 09。独立核对移入子网的每一个端点。
    state = m11.fixture()
    fin = state["finishing"]
    board = s13.merge(move, host)
    codes = {k: v["code"] for k, v in board["components"].items()}
    pins = {k: v["pins"] for k, v in board["components"].items()}
    for net in board["networks"]:
        assert sum(list(p.values()).count(net) for p in pins.values()) >= 2
    assert len(pins) == 7 and len(board["networks"]) == 6
    for ref, row in s13.extract(req)["topology"].items():
        assert pins[move["target"]["refs"][ref]] == {
            k: move["net_map"][n] for k, n in row["pins"].items()
        }
    record = read_json(next(CASE.parent.glob("case-09-*/review.json")))
    result = m09.assess(fin, record, m09.Fixture(fin["handoff"]["M09"], record["model"]), [])
    assert result["review_ready"] and not result["rounds"][-1]
    result["handoff"]["M11"] = {"sources": {"schematic": digest(pins), "pcb": digest(move["layout"])}}
    ready = {"data_kind": "fixture", "review_ready": True}
    state.update(
        requirements_baseline=host["requirements"],
        drc_review=result,
        schematic=dict(
            **ready,
            revision=host["version"],
            fingerprint=digest(board),
            erc={"errors": 0, "violations": []},
            handoff={"board": host["board"], "part_codes": codes, "pin_nets": pins, "S13": move},
        ),
        layout=dict(
            **ready,
            fingerprint=digest(board),
            layout_digest=digest(move["layout"]),
            handoff={"M07": {"s13_id": move["id"]}},
        ),
        routing=dict(
            **ready,
            metrics={"coverage_pct": 100},
            layout_digest=digest(move["layout"]),
            routing_digest=fin["handoff"]["M09"]["routing_digest"],
            handoff={"M08": {"pcb_uuid": result["pcb_uuid"]}},
        ),
        manual_review=dict(
            **ready,
            required=["Reg"],
            datasheets_read=[{"code": "Reg", "revision": "A", "ref": "Demo Reg"}],
        ),
    )
    audit = {
        "data_kind": "fixture",
        "fingerprint": digest(board),
        "not_applicable": {
            k: "本合成记录只核对稳压器热裕量" for k in sorted(s10.KINDS - {"thermal"})
        },
        "excluded_pins": {
            ref + "." + k: "局部模拟范围外"
            for ref, p in pins.items()
            for k in p
            if ref + "." + k != "U11.1"
        },
        "rows": [
            {
                "kind": "thermal",
                "net": "+12V",
                "pins": ["U11.1"],
                "ambient_c": 60,
                "tj_max_c": 125,
                "loss_w": 0.5,
                "theta_ja": 50,
                "reserve_c": 15,
                "board_matched": True,
                "sources": {
                    "U11": {
                        "page": 8,
                        "revision": "A",
                        "document": "Demo Reg",
                        "section": "Thermal",
                        "code": "Reg",
                    }
                },
            }
        ],
    }
    s10.attach(state, result, audit, folder)
    assert result["handoff"]["S10"]["ready"]
    result["handoff"]["S13"] = s13.regression(state, result)
    record = read_json(next(CASE.parent.glob("case-11-*/request.json")))
    record.update(version=host["version"], selections=["report"])
    record["firmware_contract"]["compatibility"][0]["hardware"] = host["version"]
    manifest = m11.publish(
        state, record, folder, "fixture", None, lambda: None, record["fixture_timestamp"]
    )
    m11.verify(ROOT / manifest["folder"], manifest, state)
    assert manifest["S13"]["id"] == move["id"]
    return state, audit, manifest


def run():
    capture_test()
    req = read_json(CASE / "request.json")
    original = deepcopy(req)
    asset = s13.extract(req)
    move = s13.adapt(req, asset)
    sch, pcb = s13.drafts(move)
    assert asset["grade"] == move["grade"] == "参考级"
    assert [c["after"] for c in move["calculations"]] == ["R23000", "C2", "D12"]
    assert req == original and len(asset["topology"]) == 6 and "J1" not in asset["topology"]
    blocked = []

    def reject(label, func):
        try:
            func()
        except ValueError:
            blocked.append(label)
        else:
            raise AssertionError(label)

    rows = {}
    for p in move["components"].values():
        row = rows.setdefault(
            p["code"],
            {
                "code": p["code"],
                "mpn": p["mpn"],
                "package": p["package"],
                "quantity": 0,
                "editor_ref": p["library_ref"],
                "pins": {"datasheet": p["pads"]},
            },
        )
        row["quantity"] += 1
    plan = {
        "s13": {"id": move["id"], "file": (CASE / "request.json").relative_to(ROOT).as_posix()},
        "data_kind": "fixture",
        "parts": list(rows.values()),
    }
    assert s13.select(plan, req["target"]) == move
    reject(
        "方案摘要失效", lambda: s13.select(dict(plan, s13=dict(plan["s13"], id="old")), req["target"])
    )
    for name, change in [
        ("源快照变化", lambda r: r["asset"]["snapshot"].update(sha256="old")),
        ("遗漏支路", lambda r: r["asset"]["members"].pop("R2")),
        ("分离器件未指定", lambda r: r["asset"].update(seeds=["U1"])),
        ("内部网络冲突", lambda r: r["target"]["existing_nets"].append("AUX_FB")),
        ("位号冲突", lambda r: r["target"]["refs"].update(D1="J2")),
        ("控制电平不足", lambda r: r["target"]["ports"]["EN"].update(voh_min=1.7)),
        ("接口协议变化", lambda r: r["target"]["ports"]["EN"].update(protocol="SPI")),
        ("电源越限", lambda r: r["target"]["ports"]["VIN"].update(range_v=[17, 18])),
        ("反馈网络错接", lambda r: r["asset"]["rules"][0].update(fixed="R3")),
        ("滤波无可选值", lambda r: r["target"]["conditions"]["C1"].update(cutoff_hz=1)),
        ("钳位裕量不足", lambda r: r["target"]["conditions"]["D1"].update(limit_v=16)),
        ("脉冲条件不同", lambda r: r["target"]["conditions"]["D1"].update(waveform="Other")),
        ("禁布区占满", lambda r: r["target"].update(keepouts=[[0, 0, 30, 20]])),
        ("分区超出异形板框", lambda r: r["target"]["zones"].update(开关电源=[8, 0, 28, 19])),
        ("分区重叠", lambda r: r["target"]["zones"].update(输入保护=[0, 0, 10, 19])),
    ]:
        bad = deepcopy(req)
        change(bad)
        reject(name, lambda bad=bad: s13.adapt(bad, s13.extract(bad)))
    bad = deepcopy(sch["components"])
    bad["U11"]["pins"]["4"]["net"] = "GND"
    reject("移植错脚", lambda: s13.schematic(move, sch, bad))
    bad = deepcopy(pcb)
    bad["parts"]["D11"]["zone"] = "模拟采样"
    reject("摆位越区", lambda: s13.placement(move, bad))
    with TemporaryDirectory(dir=CASE) as tmp:
        folder = Path(tmp)
        f = folder / "Asset.json"
        f.write_text(json.dumps(asset), encoding="utf8")
        prior = dict(
            req, asset_ref={"file": f.relative_to(ROOT).as_posix(), "sha256": file_digest(f)}
        )
        del prior["asset"]
        assert s13.extract(prior) == asset
        f.write_text(json.dumps(dict(asset, grade="已验证")), encoding="utf8")
        prior["asset_ref"]["sha256"] = file_digest(f)
        reject("资产标签被篡改", lambda: s13.extract(prior))
        state, audit, manifest = exercise(req, move, req["host"], folder)
        proof = s13.qualify(move, state)
        assert proof["grade"] == "参考级"
        reject(
            "发布缺回归",
            lambda: m11.verify(ROOT / manifest["folder"], dict(manifest, S13=None), state),
        )
        for name, change in [
            ("ERC 非零", lambda s: s["schematic"]["erc"].update(errors=1)),
            ("DRC 非零", lambda s: s["drc_review"].update(drc_count=1)),
            ("布局变化", lambda s: s["layout"].update(layout_digest="other")),
            ("回归丢失", lambda s: s["drc_review"]["handoff"].pop("S13")),
            ("擅自升级", lambda s: s["drc_review"]["handoff"]["S13"].update(grade="已验证")),
        ]:
            bad = deepcopy(state)
            change(bad)
            reject(name, lambda bad=bad: s13.guard(bad))
        bad = deepcopy(state)
        audit["rows"][0]["loss_w"] = 2
        s10.attach(bad, bad["drc_review"], audit, folder)
        reject("热裕量不足", lambda: s13.guard(bad))
        bench = folder / "demo.json"

        def receipt(**fields):
            row = {
                "data_kind": "fixture",
                "type": "bench",
                "binding": proof["binding"],
                "version": "v0.1",
                "sample": "模拟",
                "reviewer": "模拟",
                "passed": True,
                "conditions": "模拟",
                "scope": move["name"],
                "measurements": [{"point": "OUT", "value": 3.3, "min": 3.2, "max": 3.4, "unit": "V"}],
            }
            row.update(fields)
            bench.write_text(json.dumps(row), encoding="utf8")
            return {"file": bench.relative_to(ROOT).as_posix(), "sha256": file_digest(bench)}

        assert s13.qualify(move, state, receipt())["grade"] == "参考级"
        reject("移植前套用源板记录", lambda: s13.qualify(move, state, receipt(version="v0.3")))
        reject("旧板证据", lambda: s13.qualify(move, state, receipt(binding=asset["binding"])))
        reject("仿真冒充实测", lambda: s13.qualify(move, state, receipt(type="simulation")))
        reject("缺测量值", lambda: s13.qualify(move, state, receipt(measurements=[])))
    return {
        "scope": "模拟 CLI 及局部网表，M09 合成几何、S10 解析估算及 M11 临时报告，未验证真实工程",
        "components": len(move["components"]),
        "ports": len(asset["ports"]),
        "source_grade": asset["grade"],
        "changes": move["calculations"],
        "margins": move["margins"],
        "regression": proof,
        "thermal": state["drc_review"]["handoff"]["S10"]["checks"][0]["values"],
        "blocked": blocked,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
