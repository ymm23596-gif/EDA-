"""STM32F103 两种封装的声明式电路。坐标采用 A4 左上角向下的 10 mil 网格。"""
from pathlib import Path
import csv
import json
from collections import Counter

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "projects/STM32"
PARTS = json.loads((HERE / "parts.json").read_text(encoding="utf8"))


def circuit(chip):
    large = chip == "ZET6"
    assert chip in ("C8T6", "ZET6")
    with (HERE / (chip + "-pins.csv")).open(encoding="utf8") as f:
        pins = {r["pin"]: r["manual"] for r in csv.DictReader(f)}
    parts = {}
    sections = [[], []]

    def add(ref, code, title, nets, x, y, page=1):
        if isinstance(nets, str):
            nets = {str(i+1): v for i, v in enumerate(nets.split())}
        assert ref not in parts and code in PARTS
        parts[ref] = dict(ref=ref, code=code, title=title, nets=nets, x=x, y=-y, page=page)

    def frame(p, x, y, w, h, text):
        sections[p].append([x, -y, w, h, text])

    special = {"VSSA":"GND","VREF-":"GND","VREF+":"VDDA","VBAT":"3V3",
               "OSC_IN":"HSE_IN","OSC_OUT":"HSE_OUT","NC":None}
    nets = {i:special.get(v, "3V3" if v.startswith("VDD_") else "GND" if v.startswith("VSS_") else v)
            for i,v in pins.items()}
    add("U1","C8287" if large else "C8734","STM32F103"+chip,nets,212,418 if large else 320,0)
    frame(0,53,34 if large else 120,320,760 if large else 395,"主控  /  REQ-01")
    add("J2","C5156614","SWD","3V3 PA13 GND PA14 NRST",483,646 if large else 501,0)
    add("J3","C5116483","USART1","GND PA9 PA10 GND",600,646 if large else 501,0)
    frame(0,400,580 if large else 430,245,124,"调试与串口  /  REQ-03")
    exclusions = {"PA9","PA10","PA13","PA14"}
    size = 36 if large else 24
    for edge in range(4 if large else 2):
        group = [v for i,v in pins.items() if edge*size<int(i)<=(edge+1)*size
                 and v.startswith("P") and v not in exclusions]
        target = 30 if large else 20
        group = ["GND"] + group + ["GND"]*(target-len(group)-2) + ["3V3"]
        assert len(group)==target
        if large:
            for j in range(2):
                add("J"+str(4+edge*2+j),"C124373","GPIO "+str(edge+1)+"AB"[j],
                    " ".join(group[j*15:j*15+15]),505+edge*167,176+239*j,0)
        else:
            add("J"+str(4+edge),"C124374","GPIO "+str(edge+1)," ".join(group),583+290*edge,250,0)
    frame(0,400,48 if large else 80,674 if large else 604,496 if large else 310,"扩展排针  /  2.54 mm  /  REQ-03")
    frame(1,57,55,554,215,"USB-C 输入与保护  /  5 V ONLY  /  REQ-02")
    add("J1","C456012","USB-C",dict(A12="GND",B12="GND",A9="VBUS",B9="VBUS",A5="CC1",B5="CC2",**{"7":"GND"}),166,155)
    add("F1","C70076","500mA","VBUS 5V",470,108)
    for j in range(2):
        add("R"+str(j+1),"C23186","5.1k",f"CC{j+1} GND",329,164+61*j)
        add("D"+str(j+1),"C2827694","ESD 5V",f"CC{j+1} GND",506,164+61*j)
    frame(1,632,55,468,215,"3.3 V 稳压与模拟滤波  /  REQ-02")
    add("U2","C150746","AP7333-33","5V 3V3 GND",865,138)
    add("C1","C19666","4.7u","5V GND",710,140)
    add("C2","C116352","1u","3V3 GND",1016,140)
    add("FB1","C165809","60R@100M","3V3 VDDA",717,226)
    add("C3","C116352","1u","VDDA GND",865,226)
    add("C4","C14663","100n","VDDA GND",1016,226)
    frame(1,57,291,408,148,"8 MHz 晶振  /  REQ-02")
    add("Y1","C889706","8MHz","HSE_IN HSE_OUT",260,342)
    add("C5","C32949","10p","HSE_IN GND",157,401)
    add("C6","C32949","10p","HSE_OUT GND",361,401)
    frame(1,485,291,615,148,"复位与串口启动  /  REQ-03")
    add("SW1","C455280","RESET","NRST GND",584,350)
    add("R3","C25804","10k","3V3 NRST",584,409)
    add("C7","C14663","100n","NRST GND",779,350)
    add("SW2","C455280","BOOT","3V3 BOOT0",779,409)
    add("R4","C25804","10k","BOOT0 GND",994,350)
    add("R5","C25804","10k","PB2 GND",994,409)
    frame(1,57,460,585,296,"电源去耦  /  VBAT 与各 VDD  /  REQ-02")
    for j in range(13 if large else 5):
        add("C"+str(8+j),"C19666" if j==0 else "C14663","4.7u" if j==0 else "100n",
            "3V3 GND",130+146*(j%4),521+66*(j//4))
    frame(1,662,460,438,165,"用户输入与状态灯  /  REQ-03")
    add("R6","C21190","1k","PB0 LED_A",771,514)
    add("D3","C965799","RED","GND LED_A",989,514)
    add("R7","C25804","10k","3V3 PA0",771,584)
    add("SW3","C455280","USER","PA0 GND",989,584)
    counts = Counter(net for item in parts.values() for net in item['nets'].values() if net)
    assert min(counts.values())>=2
    assert sum(v is None for v in nets.values())==int(large)
    return dict(chip=chip,parts=parts,frames=sections)


if __name__=="__main__":
    for chip in ("C8T6","ZET6"):
        spec=circuit(chip)
        (HERE/(chip+".json")).write_text(json.dumps(spec,ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")
        print(chip,len(spec["parts"]))
