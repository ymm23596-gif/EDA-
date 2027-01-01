"""ESP32-WROOM-32E-N4 评审板。原理图使用专业版 10 mil 网格，PCB 使用 mm。"""

from collections import Counter
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
PIN_NAMES = """GND 3V3 EN SENSOR_VP SENSOR_VN IO34 IO35 IO32 IO33 IO25 IO26 IO27 IO14 IO12
GND IO13 NC NC NC NC NC NC IO15 IO2 IO0 IO4 IO16 IO17 IO5 IO18 IO19 NC IO21 RXD0 TXD0 IO22 IO23 GND GND""".split()
GPIO_A = "GND IO13 IO12 IO14 IO27 IO26 IO25 IO33 IO32 IO35 IO34 IO39 IO36 EN 3V3"
GPIO_B = "GND IO15 IO2 IO0 IO4 IO16 IO17 IO5 IO18 IO19 IO21 IO22 IO23 3V3 GND"


def circuit():
    parts = {}
    frames = [[], []]
    notes = [[], []]

    def add(ref, code, title, nets, x, y, page=1):
        if isinstance(nets, str):
            nets = {
                str(i): net if net != "-" else None
                for i, net in enumerate(nets.split(), 1)
            }
        if ref in parts:
            raise ValueError(ref)
        parts[ref] = dict(
            ref=ref, code=code, title=title, nets=nets, x=x, y=-y, page=page
        )

    def frame(p, x, y, w, h, title):
        frames[p].append([x, -y, w, h, title])

    # 表 3。SENSOR_VP/VN 作为输入 IO36/39 引出，NC 不做 GPIO。
    aliases = {"NC": None, "SENSOR_VP": "IO36", "SENSOR_VN": "IO39"}
    module = {str(n): aliases.get(s, s) for n, s in enumerate(PIN_NAMES, 1)}
    frame(
        0, 60, 60, 365, 380, "01   无线主控    /    ESP32-WROOM-32E-N4    /    REQ-01"
    )
    add("U1", "C701341", "ESP32-WROOM-32E-N4", module, 245, 250, 0)
    frame(0, 455, 60, 635, 380, "02   两侧 GPIO 扩展    /    2.54 mm    /    REQ-03")
    add("J3", "C124373", "GPIO-A", GPIO_A, 655, 245, 0)
    add("J4", "C124373", "GPIO-B", GPIO_B, 940, 245, 0)
    frame(0, 60, 465, 365, 195, "03   外接 3.3 V 串口    /    REQ-04")
    add("J2", "C5116483", "UART0", "GND RXD0 TXD0 GND", 243, 555, 0)
    frame(0, 455, 465, 635, 195, "04   下载与启动    /    接口约束")
    notes[0] = [
        [88, -409, "17–22、32 脚保留 NC。39 脚为多焊盘接地。"],
        [500, -388, "IO34 / 35 / 36 / 39 仅输入，无内部上拉或下拉。"],
        [500, -411, "上电时请勿从外部驱动 IO0 / 2 / 5 / 12 / 15。"],
        [88, -626, "USB-C 仅供电，串口模块不向本板供电。"],
        [485, -518, "01   J2 接 3.3 V TTL。主机 TX → RXD0，主机 RX ← TXD0，地相连。"],
        [485, -555, "02   按住 BOOT，按下并释放 EN，再释放 BOOT。"],
        [485, -592, "03   下载结束后，单按 EN 复位并启动程序。"],
        [485, -629, "04   无线模组天线伸出板外，请避开金属与线缆。"],
    ]
    frame(1, 55, 50, 535, 238, "05   USB-C 输入及保护   /   仅供电    /    REQ-02")
    add(
        "J1",
        "C456012",
        "USB-C",
        {
            "A12": "GND",
            "B12": "GND",
            "A9": "VBUS",
            "B9": "VBUS",
            "A5": "CC1",
            "B5": "CC2",
            "7": "GND",
        },
        164,
        165,
    )
    add("F1", "C70076", "500mA", "VBUS 5V", 445, 107)
    for i in range(2):
        add("R" + str(i + 1), "C23186", "5.1k", f"CC{i + 1} GND", 345, 176 + 66 * i)
        add("D" + str(i + 1), "C2827694", "ESD 5V", f"CC{i + 1} GND", 505, 176 + 66 * i)
    frame(1, 610, 50, 490, 238, "06   3.3 V 稳压    /    REQ-02")
    add("U2", "C51118", "AP2112K-3.3", "5V GND 5V - 3V3", 850, 130)
    add("C1", "C19666", "4.7u", "5V GND", 715, 220)
    add("C2", "C19666", "4.7u", "3V3 GND", 988, 220)
    frame(1, 55, 309, 535, 205, "07   EN 上电延时与手动复位    /    REQ-04")
    add("R3", "C25804", "10k", "3V3 EN", 183, 392)
    add("C3", "C93816", "1u", "EN GND", 421, 392)
    add("SW1", "C455280", "EN", "EN GND", 421, 467)
    frame(1, 610, 309, 490, 205, "08   下载键与启动配置    /    REQ-04")
    add("R4", "C25804", "10k", "3V3 IO0", 725, 392)
    add("SW2", "C455280", "BOOT", "IO0 GND", 967, 392)
    add("R5", "C25804", "10k", "IO2 GND", 725, 467)
    add("R6", "C25804", "10k", "IO12 GND", 967, 467)
    frame(1, 55, 535, 535, 143, "09   模组就近储能和高频去耦    /    REQ-02")
    for i in range(3):
        add(
            f"C{i + 4}",
            "C14663" if i == 2 else "C15850",
            "100n" if i == 2 else "10u",
            "3V3 GND",
            151 + i * 163,
            610,
        )
    frame(1, 610, 535, 490, 143, "10   用户指示灯   /   IO18 高电平点亮    /    REQ-05")
    add("D3", "C965799", "RED", "GND LED_A", 722, 610)
    add("R7", "C21190", "1k", "LED_A IO18", 967, 610)
    notes[1] = [
        [
            82,
            -707,
            "5 V 输入。3.3 V 总平均负载暂限 200 mA，须验证 Wi-Fi 发射温升与跌落。",
        ]
    ]
    counts = Counter(
        net for item in parts.values() for net in item["nets"].values() if net
    )
    if min(counts.values()) < 2:
        raise ValueError([n for n, c in counts.items() if c < 2])
    return dict(chip="ESP32-WROOM-32E-N4", parts=parts, frames=frames, notes=notes)


def validate_library(geometry):
    rows = []
    for ref, p in circuit()["parts"].items():
        g = geometry[p["code"]]
        names = {i["pinNumber"]: i["pinName"] for i in g["s"]["pins"]}
        pads = Counter(i["padNumber"] for i in g["f"]["pads"])
        expected = Counter({n: 1 for n in p["nets"]})
        if ref == "U1":
            expected["39"] = 9
        if ref == "J1":
            expected["7"] = 4
        if (
            len(names) != len(g["s"]["pins"])
            or set(names) != set(expected)
            or pads != expected
        ):
            raise ValueError(f"{ref} 引脚和实体焊盘映射不符")
        truth = {
            "U1": PIN_NAMES,
            "U2": "VIN GND EN NC VOUT".split(),
            "D3": ["K", "A"],
        }.get(ref)
        if truth and [names[str(i)] for i in range(1, len(truth) + 1)] != truth:
            raise ValueError(f"{ref} 手册引脚名不符")
        for n, net in p["nets"].items():
            rows.append([ref, p["code"], n, names[n], net, pads[n]])
    return rows


if __name__ == "__main__":
    print(json.dumps(circuit(), ensure_ascii=False, indent=2))
