"""同版模拟工程。只声明数据，流水线使用 AST 解析。"""

BOARD = {
    "board": "Demo14",
    "requirements": ["REQ-14"],
    "components": {
        "U1": {
            "code": "ITEM-U1",
            "package": "DEMO-U1",
            "pins": {"1": "CLK12M", "2": "D_P", "3": "D_N", "5": "GND", "7": None},
        },
        "U2": {
            "code": "ITEM-U2",
            "package": "DEMO-U2",
            "pins": {"1": "CLK12M", "2": "D_P", "3": "D_N", "4": "VDD", "5": "GND"},
        },
        "U3": {"code": "ITEM-U3", "package": "DEMO-U3", "pins": {"1": "VDD"}},
        "U4": {"code": "ITEM-U4", "package": "DEMO-U4", "pins": {"1": "IO"}},
        "U5": {"code": "ITEM-U5", "package": "DEMO-U5", "pins": {"1": "IO"}},
    },
    "networks": {
        "CLK12M": {"kind": "clock", "controlled": True, "critical": True},
        "D_P": {
            "kind": "differential",
            "pair": "D_N",
            "protocol": "USB",
            "high_speed": True,
        },
        "D_N": {
            "kind": "differential",
            "pair": "D_P",
            "protocol": "USB",
            "high_speed": True,
        },
        "VDD": {"kind": "power"},
        "GND": {"kind": "ground"},
        "IO": {"kind": "signal"},
    },
    "data_kind": "fixture",
    "version": "1.0",
    "inputs": {
        "layout": "tests/case-14-m14-authoring/layout.json",
        "routing": "tests/case-14-m14-authoring/routing.json",
        "finish": "tests/case-14-m14-authoring/finish.json",
        "review": "tests/case-14-m14-authoring/review.json",
        "release": "tests/case-14-m14-authoring/release.json",
    },
}
