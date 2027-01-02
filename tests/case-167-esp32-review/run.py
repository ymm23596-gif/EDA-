"""不启动客户端，验证 ESP32 声明、多重焊盘、四层读回和文件协作入口边界。"""

import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "src"))
from esp32.audit import expected, verify_endpoints
from esp32.stack import verify, TARGET
from esp32.layout import layout
from esp32.frame import fit_sheet
from routing_style import defects, inspect_routes
import studio_transport as rpc


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("检查器未拒绝错误样本")


pins, pads = expected()
assert verify_endpoints(pins, pins, pads) == dict(
    parts=25, nets=34, pads=134, connected=115
)
assert pins["J2"] == {"1": "GND", "2": "RXD0", "3": "TXD0", "4": "GND"}
assert pins["U1"]["2"] == "3V3" and pins["U1"]["3"] == "EN"
assert not ({"17", "18", "19", "20", "21", "22", "32"} & pins["U1"].keys())
assert ["39", "GND", 9] in pads["U1"] and ["7", "GND", 4] in pads["J1"]
reject(verify_endpoints, pins, {**pins, "J2": {**pins["J2"], "2": "TXD0"}}, pads)
reject(
    verify_endpoints,
    pins,
    pins,
    {**pads, "U1": [v for v in pads["U1"] if v[0] != "39"]},
)
stack = {
    "layers": [
        {
            "kind": "copper" if k in (1, 15, 16, 2) else "other",
            "layerId": k,
            "thickness": v,
        }
        for k, v in {5: 0.394, **TARGET, 6: 0.394}.items()
    ]
}
assert abs(verify(stack) - 1.6) < 0.001
reject(verify, {"layers": [l for l in stack["layers"] if l["layerId"] != 15]})
stack["layers"][2]["thickness"] += 2
stack["layers"][-3]["thickness"] -= 2
reject(verify, stack)
reject(fit_sheet, "", 0)
cfg = layout()
assert set(cfg["places"]) == set(pins)
assert all(
    0 < x < cfg["w"] and 0 < y < cfg["h"] and a % 90 == 0
    for x, y, a in cfg["places"].values()
)
reject(rpc.artwork, "ESP32", "../pcb")
reject(rpc.artwork, "ESP32", "native")


def walk(*points):
    return [(1, *a, *b, 0.2) for a, b in zip(points, points[1:])]


# 打散线段、翻转端点、把直段拆成两条，都不能掩盖台阶。
steps = walk((0, 0), (4, 0), (7, 3), (10, 3), (15, 3), (18, 6), (22, 6))
steps[2] = (1, 10, 3, 7, 3, 0.2)
shuffled = steps[2:] + steps[:2]
assert [e["problem"] for e in defects("EN", shuffled)] == ["连续台阶"]
assert not defects("EN", steps, terminals={(1, 7, 3)})
assert not defects("EN", steps + walk((10, 3), (10, 7)))
assert not defects("EN", walk((0, 0), (4, 4), (11, 4), (13, 6), (13, 8)))
assert defects("EN", walk((0, 0), (8, 1)))
assert defects("EN", walk((0, 0), (2, 0), (2, 2)), terminals={(1, 2, 0)})
legs = walk((0, 0), (2, 0)) + walk((3, 1), (3, 3))
assert not defects("EN", legs, [(1, 2, 0, 3, 1, 0.2, 90)])
assert not defects("EN", legs, [(1, 3, 1, 2, 0, 0.2, -90)])
assert defects("EN", legs, [(1, 2, 0, 3, 1, 0.2, -90)])

# 共线合并后，铜线中间的同层同网焊盘仍是实际端子。异网和异层不能分断路径。
for net, layer, expected_fault in (("EN", 1, False), ("IO0", 1, True), ("EN", 2, True)):
    contacts = {"U1": [["1", net, 12.5, 3, 0, [], layer]]}
    assert bool(inspect_routes({"EN": {"lines": steps}}, contacts)) == expected_fault
from board_review import power, connectors, review

parts = {"U9": ("MT3608", ""), "U8": ("DW01A", ""), "R2": ("", "0R")}
example = {
    "U9": {"1": "X", "4": "IN"},
    "L8": {"1": "X", "2": "OUT"},
    "D6": {"1": "X", "2": "OUT"},
    "U8": {"2": "P", "6": "G"},
    "R2": {"1": "G", "2": "P"},
}
assert len(power(parts, example)) == 3
example["L8"]["2"] = "IN"
example["R2"]["2"] = "Q"
assert not power(parts, example)
rect = ["R", 0, 100, 200, 100, 0, 0]
plug = {"layerId": 1, "angle": 90, "x": 10, "y": 50}


def direction():
    return connectors(
        {("COMPONENT", "a"): plug},
        {"a": {"Designator": "J1", "Footprint": "c"}},
        {"c": "USB-C-SMD_CQ-USB-TYPE-C"},
        rect,
    )["J1"]


assert "疑似" in direction()
plug["angle"] = 270
assert "疑似" not in direction()
plug["layerId"] = 2
assert direction() == "人工核对"
reject(review, "unsupported.eprj3")
samples = root / "examples/workbuddy-20270102"
if samples.exists():
    battery = review(samples / "18650-review-only.epro2")
    mcu = review(samples / "STM32H7-unfinished.epro2")
    assert not battery["release"] and not mcu["release"]
    assert battery["pad_records"] == 93 and len(battery["power_review"]) == 4
    assert mcu["via_sizes_mm"]["0.45/0.20"] == 13 and len(mcu["pages"]) == 8
    assert mcu["off_axis_raw"]["at_least_0.01_mm"] == 438
    assert all("疑似" in mcu["connectors"][r] for r in ["J2", "J4"])
import tempfile
from unittest.mock import patch
import onepass as op
import manual_blocks as blocks

reject(blocks.require_capacity, 1000, 500)
reject(blocks.require_capacity, True, 500)
reject(op.parse, "开发板 XYZ12345")
reject(op.parse, "ESP32 1A")
reject(op.parse, "艺板线稿[[0,2,30,30,1]]")
reject(op.parse, "艺板线稿[[10,10,30,30,3]]")
import eda_agent

vector = eda_agent.review(
    json.dumps(
        dict(
            summary="线稿",
            questions=[],
            tool="design",
            arguments=dict(text="艺板线稿[[10,10,30,30,0.4]]"),
        )
    )
)
assert eda_agent.bind_design(vector, "雪山艺板")["tool"] == "design"
reject(eda_agent.bind_design, vector, "ESP32开发板")
reply = eda_agent.review(
    json.dumps(
        dict(
            summary="开发板",
            questions=[],
            tool="design",
            arguments=dict(text="ESP32 100mA"),
        )
    )
)
reject(eda_agent.bind_design, reply, "ESP32 1A")
reject(op.parse, "ESP32 删除旧工程")
assert op.parse("电机驱动 1A")["card"]["sense_ohm"] == 0.2
assert op.parse("快充取电")["card"]["pins"][16] == "VBUS_EN_SNK"
assert op.parse("蓝牙开发板")["chip"] == "ESP32"
with (
    tempfile.TemporaryDirectory(dir=root / ".local") as tmp,
    patch("onepass.base", return_value=Path(tmp)),
):

    def create(text, job=""):
        offer = op.plan(text, job)
        return op.build(text, offer["approval"], job, progress=lambda _: None)

    reject(op.build, "ESP32", "invalid")
    art = create("金字塔艺板")
    assert not art["release"] and "bom.csv" not in art["files"]
    png = (Path(art["path"]) / "proof.png").read_bytes()
    token = op.plan("照片艺板", photo=png)["approval"]
    photo = op.build("照片艺板", token, "", False, png, lambda _: None)
    assert op.read(Path(photo["path"]) / "review.json")["strokes"] > 100
    for name in ("C8T6", "ZET6", "ESP32"):
        first = create(name + " 开发板，闪灯，优化布线 3轮")
        d = Path(first["path"])
        assert op.read(d / "order-review.json")["submitted"] is False
        assert len(op.read(d / "review.json")["routing"]) == 4
        assert "{{" not in (d / "try.html").read_text("utf8")
        job = first["job"]
        reject(op.proposal, job, "把U1换成BAD000")
        if name == "C8T6":
            assert op.proposal(job, "把U1换成STM32F103ZET6")["pin_count"] == 144
        before = op.plan("改成 200ms", job)
        second = create("改成按键点亮", job)
        assert (Path(second["path"]) / "Design.epro2").read_bytes() == (
            d / "Design.epro2"
        ).read_bytes()
        reject(op.build, "改成 200ms", before["approval"], job)
        reject(op.undo, job, first["version"])
        assert op.undo(job, second["version"])["version"] == first["version"]
        (d / "logic.json").write_bytes(b"{}")
        reject(op.current, job)
print(json.dumps({"passed": True, "online_calls": 0, "eda_writes": 0}))
