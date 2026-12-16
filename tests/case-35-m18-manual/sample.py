"""合成指示灯回路，所有页码、型号和工作条件均为案例输入。"""

from m10 import digest
from m18_facts import collect

BOM = """Designator,Model,Footprint,Quantity
J1,DEMO-PORT,HDR-2,1
R14,1kΩ,0603,1
LED1,DEMO-RED,LED-0603,1
"""
NET = """[
R14
0603
1k
]
(
PC13
J1-1
R14-1
)
(
灯正极
R14-2
LED1-A
)
(
GND
LED1-K
J1-2
)
"""
PAGES = [
    dict(
        index=1,
        name="接口",
        frame=[0, 0, 300, 210],
        modules={},
        components=[dict(ref="J1", box=[15, 170, 35, 186], text="接口电路", branch="指示灯输入")],
    ),
    dict(
        index=2,
        name="输出",
        frame=[0, 0, 300, 210],
        modules={"指示电路": {"box": [100, 0, 298, 140]}},
        components=[
            dict(ref="R14", box=[218, 32, 236, 46], branch="状态灯支路"),
            dict(ref="LED1", box=[256, 36, 273, 51], branch="状态灯支路"),
        ],
    ),
]


def sample():
    parts, _ = collect(BOM.encode(), NET, PAGES)
    notes = {}
    for ref, easy, pro, basis, impact in [
        (
            "J1",
            ["J1 把外部信号接到板上。", "第 1 脚接控制信号。", "第 2 脚让电流回到电源。"],
            ["J1 是本回路的输入接口。", "1 脚引入 PC13。", "2 脚接 GND，形成返回路径。"],
            "示例输入为 3.3 V，1 脚相对 2 脚测量。",
            "外部信号无法进入回路",
        ),
        (
            "R14",
            [
                "R14 限制流过灯的电流。",
                "它让一部分电压落在电阻两端。",
                "同样电压下，电阻越大，流过的电流越小。",
            ],
            [
                "R14 与 LED1 串联限流。",
                "PC13 高电平时，电阻承担输入与灯正向电压之差。",
                "电流估算忽略输出内阻。",
            ],
            "示例条件 U = 3.3 V，灯压降 2.0 V。I = (3.3 − 2.0) / 1000 = 1.3 mA。",
            "回路断开，灯不亮",
        ),
        (
            "LED1",
            [
                "LED1 用亮灭显示输入状态。",
                "它是通电后能发光的二极管，电流有方向。",
                "电流从 A 脚流向 K 脚时发光。",
            ],
            ["LED1 是状态指示负载。", "阳极 A 经 R14 接 PC13。", "阴极 K 回到 GND。"],
            "示例正向压降 2.0 V，在 1.3 mA 下功率约 2.6 mW。",
            "失去光学指示",
        ),
    ]:
        common = dict(
            function=impact, debug="无法通过灯的亮灭观察输入变化。", test="点灯检查无法得到预期亮度。"
        )
        notes[ref] = dict(
            easy=dict(role=easy, **common),
            pro=dict(role=pro, page="案例虚构手册第 2 页，仅用于演示", basis=basis, **common),
            effect="失去该功能",
            works=True,
            required=False,
            feature="状态指示",
            wiring=True,
            polarity=True,
            parameters=True,
            load=ref != "J1",
            replace="有条件",
            limits={
                "J1": "DEMO-PORT-B，须核对引脚顺序及间距。",
                "R14": "DEMO-R1K，须核对阻值、封装和功率。",
                "LED1": "DEMO-RED-B，须核对极性、亮度和压降。",
            }[ref],
            pending=["示例未提供外部输入负载条件"] if ref == "J1" else [],
        )
    return dict(
        project="指示灯演示板",
        version="v0.1",
        bom=BOM,
        netlist=NET,
        timestamp="2026-12-16 · 合成案例",
        manual=dict(
            enabled=True,
            pages=PAGES,
            notes=notes,
            facts_digest=digest(parts),
            cross={"R14": ["接口电路"]},
        ),
    )
