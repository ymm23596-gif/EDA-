"""根据实际 Drawing-Symbol_A4 原点校准两页布局。只处理官方接口回读的独立草稿。"""

import json


def fit_sheet(source, page):
    if page not in (0, 1):
        raise ValueError("无效图页")
    data = [
        tuple(map(json.loads, row.rstrip("|").split("||", 1)))
        for row in source.splitlines()
        if row.strip()
    ]
    frames = [
        (h["id"], v)
        for h, v in data
        if h["type"] == "COMPONENT"
        and "Drawing-Symbol_A4" in str(v.get("attrs", {}).get("DeviceName", ""))
    ]
    if len(frames) != 1 or frames[0][1].get("y") != 0:
        raise ValueError("图框非预期或已调整")
    fid, frame = frames[0]
    title = {
        "Drawed": "EDA Studio",
        "Reviewed": "待复核",
        "Version": "A01",
        "Page Size": "A4",
        "Company": "EDA 智绘大师",
        "Part Number": "ESP32-A01",
    }

    def shift(y):
        if page == 0:
            return y - 55 if y >= 450 else y - 25 if y >= 376 else y
        return y - 70 if y >= 525 else y - 45 if y >= 295 else y - 15

    def snap(x):
        return 5 * round(x / 5)

    for h, v in data:
        t = h["type"]
        if v is frame:
            # 新图框以左下角为原点。编辑器会重新锚定内置边框，不能移动边框来代替平移电路。
            continue
        elif t == "ATTR" and v.get("parentId") == fid:
            if v["key"] in title:
                v["value"] = title[v["key"]]
        elif t == "RECT":
            v["dotY1"] = shift(v["dotY1"])
            v["dotY2"] = shift(v["dotY2"])
            if page == 0 and v["dotY2"] == 415:
                v["dotY2"] = 395
            if page == 1 and v["dotY2"] == 273:
                v["dotY2"] = 253
            if page == 1 and v["dotY2"] == 469:
                v["dotY2"] = 454
        elif t == "TEXT":
            v["y"] = shift(v["y"])
            if page == 1 and v["y"] > 615:
                v["value"] = (
                    "5 V IN   /   3V3  平均总电流暂限 200 mA   /   发射温升与跌落待测"
                )
                v["y"] = 650
        elif t == "LINE":
            for p in ("start", "end"):
                v[p + "X"] = snap(v[p + "X"])
                v[p + "Y"] = snap(shift(v[p + "Y"]))
        elif t in ("COMPONENT", "ATTR"):
            if v.get("x") is not None and t == "COMPONENT":
                v["x"] = snap(v["x"])
            if v.get("y") is not None:
                y = shift(v["y"])
                v["y"] = (
                    snap(y) if t == "COMPONENT" or v.get("key") == "NO_CONNECT" else y
                )
    ports = {}
    for h, v in data:
        if (
            page == 1
            and h["type"] == "ATTR"
            and v.get("key") == "Name"
            and v.get("value") in ("IO2", "IO12", "IO18", "IO0", "EN")
            and v.get("align") == "LEFT_MIDDLE"
        ):
            ports[v["parentId"]] = v["value"]
    for h, v in data:
        if v is frame or v.get("parentId") == fid:
            continue
        t = h["type"]
        if t == "LINE":
            for side in ("start", "end"):
                if page == 1 and v[side + "Y"] == 420 and v[side + "X"] in (690, 930):
                    v[side + "X"] -= 45
                v[side + "Y"] -= 825
        elif t == "RECT":
            v["dotY1"] -= 825
            v["dotY2"] -= 825
        elif t in ("COMPONENT", "TEXT", "ATTR"):
            if v.get("y") is not None:
                v["y"] -= 825
            if t == "COMPONENT" and ports.get(h["id"]) in ("IO2", "IO12"):
                v["x"] -= 45
            if t == "ATTR" and v.get("parentId") in ports and v.get("key") == "Name":
                v["valueVisible"] = True
                v["x"] -= 76 if v["value"] in ("IO2", "IO12") else 32
                v["y"] -= 16
            if t == "ATTR" and v.get("key") == "NET" and v.get("value") == "LED_A":
                v.update(x=823, y=-291, valueVisible=True)
    encode = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    return "|\n".join(encode(h) + "||" + encode(v) for h, v in data)
