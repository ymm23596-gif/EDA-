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
print(json.dumps({"passed": True, "online_calls": 0, "eda_writes": 0}))
