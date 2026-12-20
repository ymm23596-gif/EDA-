"""只在内存中改变已导出的 CLI JSON。每个样本仅注入一项故障。"""

import sys
import json
import copy
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "src/stm32"))
directory = (root / sys.argv[1]).resolve(strict=True)
if not directory.is_relative_to((root / ".local").resolve()):
    raise ValueError("请使用仓库 .local 下的历史读回文件夹")
from audit import inspect

out = {}
for chip in ["C8T6", "ZET6"]:
    d = json.loads((directory / f"{chip}-last.json").read_text("utf-8-sig"))
    inspect(chip, d, True)
    rows = [
        (json.loads(x.split("||", 1)[0]), json.loads(x.rstrip("|").split("||", 1)[1]))
        for x in d["src"].splitlines()
        if x.strip()
    ]
    result = {}
    for label in [
        "飞线总数与明细矛盾",
        "单个焊盘换网",
        "全部移除 NRST 走线",
        "覆铜填充归属错误",
        "安装孔平移",
        "SWD 字样丢失",
        "等总厚介质漂移",
        "只留负片挖空",
        "屏蔽焊盘冲突",
    ]:
        v = copy.deepcopy(d)
        r = copy.deepcopy(rows)

        def kind(k):
            return [b for h, b in r if h["type"] == k]

        if "飞线" in label:
            v["rats"]["items"] = [{"net": "GND"}]
        if "单个" in label:
            kind("PAD_NET")[0]["padNet"] = "WRONG"
        if "全部移除" in label:
            assert any(b["netName"] == "NRST" for b in kind("LINE"))
            r = [(h, b) for h, b in r if h["type"] != "LINE" or b["netName"] != "NRST"]
        if "覆铜填充" in label:
            next(h for h, b in r if h["type"] == "POURED")["id"] = '["POURED","unrelated"]'
        if "安装孔" in label:
            kind("PAD")[0]["centerX"] += 40
        if "SWD" in label:
            next(b for b in kind("STRING") if b["text"] == "SWD")["text"] = "X"
        if "等总厚" in label:
            lay = [x for x in v["stack"]["layers"] if x["kind"] == "dielectric"]
            lay[0]["thickness"] += 1
            lay[-1]["thickness"] -= 1
        if "负片" in label:
            for z in kind("POURED")[0]["pourFill"]:
                z["fill"] = False
        if "屏蔽" in label:
            parent = next(
                b["parentId"]
                for b in kind("ATTR")
                if b["key"] == "Designator" and b["value"] == "J1"
            )
            pp = [
                b
                for h, b in r
                if h["type"] == "PAD_NET" and json.loads(h["id"])[1:3] == [parent, "7"]
            ]
            assert len(pp) == 4
            pp[1]["padNet"] = "3V3"
        v["src"] = "|\n".join(json.dumps(h) + "||" + json.dumps(b) for h, b in r)
        try:
            inspect(chip, v, True)
        except ValueError as e:
            result[label] = str(e)
        else:
            result[label] = None
    out[chip] = result


print(json.dumps(out, ensure_ascii=False, indent=2))
if not all(all(row.values()) for row in out.values()):
    raise SystemExit(2)
