"""Compile versioned reference layouts into new independent Pro transfer packages."""

import hashlib
import io
import json
import math
import uuid
import zipfile
from pathlib import Path

import board_review

SEEDS = {
    "C8T6": "a52734dd36ea973c2db33b182f00c70fe3159c6a722947bfab238023a22a12b9",
    "ZET6": "60430dac40ed3b8fc081708b1f24000b509107eea0cf12e238a1b38ad326bbed",
    "ESP32": "ee4818d3e80de5383c274867a8296634db7dba7ce4b4d5704a2938719c8c9344",
}


def seed(chip):
    data = (Path(__file__).parent / "seeds" / (chip + ".zip")).read_bytes()
    if hashlib.sha256(data).hexdigest() != SEEDS[chip]:
        raise ValueError("积木版本变化，须复核后才能生成")
    with zipfile.ZipFile(io.BytesIO(data)) as f:
        return f.read("circuit.epru").decode()


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def place_indicator(pcb, rounds):
    """Constrained ESP32 LED pair: shorten the signal, move the return bend with D3."""
    labels = {
        v["value"]: v
        for h, v in pcb
        if h["type"] == "ATTR" and v["key"] == "Designator"
    }
    devices = {h["id"]: v for h, v in pcb if h["type"] == "COMPONENT"}
    led, res = [devices[labels[ref]["parentId"]] for ref in ("D3", "R7")]
    if led["x"] != res["x"] or led.get("locked") or led["angle"] != 180:
        raise ValueError("指示灯布局基线变化")
    lines = [v for h, v in pcb if h["type"] == "LINE" and v["layerId"] == 1]
    (signal,) = [l for l in lines if l["netName"] == "LED_A"]
    (diagonal,) = [
        l
        for l in lines
        if l["netName"] == "GND"
        and l["startY"] == signal["endY"]
        and abs(l["startX"] - led["x"]) < 31
    ]
    (tail,) = [
        l
        for l in lines
        if l["netName"] == "GND"
        and l["startX"] == diagonal["endX"]
        and l["startY"] == diagonal["endY"]
        and l["endX"] == l["startX"]
    ]
    history = []
    selected = 0
    for i in range(rounds + 1):
        shift = round(0.1 * i / 0.0254, 4)
        gap = (led["y"] - res["y"] - shift) * 0.0254
        if gap < 2.09 or tail["startY"] - shift <= tail["endY"]:
            break
        selected = shift
        history.append(
            dict(
                method="D3 / LED_A / GND",
                segments=1,
                mm=round((signal["endY"] - signal["startY"] - shift) * 0.0254, 4),
                centre_spacing_mm=round(gap, 4),
                dy_mm=round(-shift * 0.0254, 4),
            )
        )
    for obj, field in [
        (led, "y"),
        (labels["D3"], "y"),
        (signal, "endY"),
        (diagonal, "startY"),
        (diagonal, "endY"),
        (tail, "startY"),
    ]:
        obj[field] = round(obj[field] - selected, 4)
    return history


def route(points, chip, rounds):
    """Preserve both terminal centres to within 0.01 mm; keep the resistor bypass channel."""

    def cost(ps):
        return round(0.0254 * sum(math.dist(a, b) for a, b in zip(ps, ps[1:])), 4)

    history = [{"segments": len(points) - 1, "mm": cost(points), "method": "seed"}]
    best = points
    if not rounds or chip == "ESP32":
        return best, history
    if len(points) != 6 or abs(points[0][1] - points[-1][1]) > 0.4:
        raise ValueError("LED_A 端点或拓扑变化")
    x, y = points[1]
    u, v = points[-2]
    for step in range(rounds):
        offset = points[2][1] - y
        # Retain a guarded corridor around the other resistor pad.
        h = abs(offset) + 0.3 / (step + 1)
        trial = [
            (x, y),
            (x - h, y + math.copysign(h, offset)),
            (u + h, y + math.copysign(h, offset)),
            (u, y),
        ]
        if any(
            math.dist(a, b) > 0.01 / 0.0254 for a, b in zip(trial[::3], points[::5])
        ):
            raise ValueError("超出焊盘端点偏差")
        improved = (len(trial), cost(trial)) < (len(best), cost(best))
        history.append(
            dict(method="45° LED_A", segments=3, mm=cost(trial), improved=improved)
        )
        if improved:
            best = trial
        else:
            break
    return best, history


def generate(dest, chip, parts, rounds=0, artwork=None):
    is_art = artwork is not None
    text = seed("C8T6" if is_art else chip)
    docs = []
    for line in text.splitlines():
        key, value = line.removesuffix("|").split("||", 1)
        head = json.loads(key)
        if not value:
            docs[-1][1][:] = [
                (h, b)
                for h, b in docs[-1][1]
                if (h["type"], h.get("id")) != (head["type"], head["id"])
            ]
            continue
        body = json.loads(value)
        if head["type"] == "DOCHEAD":
            docs.append((body["docType"], []))
        docs[-1][1].append((head, body))
    keep = {"BOARD", "PCB", "CONFIG"}
    if is_art:
        docs = [(k, d) for k, d in docs if k in keep]
    fresh = {
        d[0][1]["uuid"]: uuid.uuid4().hex[:16]
        for k, d in docs
        if k in {"BOARD", "SCH", "SCH_PAGE", "PCB"}
    }
    pcb = next(d for k, d in docs if k == "PCB")
    events = []
    if is_art:
        allowed = set(
            "DOCHEAD META CANVAS ACTIVE_LAYER LAYER LAYER_PHYS PRIMITIVE RULE_TEMPLATE RULE D3_ATTRIBUTE PREFERENCE SILK_OPTS".split()
        )
        outline = next(pair for pair in pcb if pair[0]["type"] == "POLY")
        pcb[:] = [pair for pair in pcb if pair[0]["type"] in allowed]
        outline[1]["path"] = [
            "R",
            0,
            50 / 0.0254,
            80 / 0.0254,
            50 / 0.0254,
            0,
            2 / 0.0254,
        ]
        pcb.append(outline)
        for k, d in docs:
            if k == "CONFIG":
                d[1][1]["defaultSheet"] = pcb[0][1]["uuid"]
        for x, y, u, v, w in artwork:
            if not (
                0 < x < 80
                and 0 < u < 80
                and 0 < y < 50
                and 0 < v < 50
                and 0.12 <= w <= 2
            ):
                raise ValueError("装饰线超出安全绘图区或宽度范围")
            a, b, c, d, width = [
                round(s / 0.0254, 4) for s in (x, 50 - y, u, 50 - v, w)
            ]
            pcb.append(
                (
                    dict(type="POLY", id=uuid.uuid4().hex[:16]),
                    dict(
                        partitionId="",
                        groupId=0,
                        layerId=3,
                        netName="",
                        path=[a, b, "L", c, d],
                        polyType="NORMAL",
                        width=width,
                        locked=False,
                        zIndex=-1,
                    ),
                )
            )
        for i, (header, _) in enumerate(pcb[1:], 1):
            header["ticket"] = i
        pcb[0][0]["ticket"] = len(pcb)
    else:
        led = [p for p in pcb if p[0]["type"] == "LINE" and p[1]["netName"] == "LED_A"]
        pts = [(b["startX"], b["startY"]) for h, b in led] + [
            (led[-1][1]["endX"], led[-1][1]["endY"])
        ]
        if any((b["endX"], b["endY"]) != pts[i + 1] for i, (_, b) in enumerate(led)):
            raise ValueError("LED_A 走线不连续")
        best, events = route(pts, chip, rounds)
        if chip == "ESP32" and rounds:
            events = place_indicator(pcb, rounds)
        if best != pts:
            for (_, b), (x, y), (u, v) in zip(led, best, best[1:]):
                b.update(startX=x, startY=y, endX=u, endY=v)
            for item in led[len(best) - 1 :]:
                pcb.remove(item)
    rows = []
    name = "Art" if is_art else chip
    for typ, doc in docs:
        for h, b in doc:
            if h["type"] == "META" and typ == "BOARD":
                b["title"] = name + "-Review"
            rows.append(compact(h) + "||" + compact(b) + "|")
    stream = "\n".join(rows)
    for old, new in fresh.items():
        stream = stream.replace(old, new)
    project = dict(
        uuid=uuid.uuid4().hex,
        title=name + "-Review",
        editorVersion="4.1.148",
        cbb_project=False,
        introduction="",
        description="Review only",
        custom_tags=[],
    )
    with zipfile.ZipFile(dest, "x", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project2.json", compact(project))
        z.writestr(name + ".epru", stream)
    docs = board_review.documents(dest)
    board = docs["PCB"][0]
    if is_art:
        if any(k not in allowed | {"POLY"} for k, _ in board) or any(
            b["layerId"] not in (3, 11) or b["netName"]
            for _, b in board_review.rows(board, "POLY")
        ):
            raise ValueError("艺板包含非装饰图元")
        return dict(art_only=True, strokes=len(artwork), release=False)
    a = board_review.attrs(board)
    actual = {}
    for key, b in board_review.rows(board, "PAD_NET"):
        _, uid, pin, *_ = json.loads(key)
        ref = a[uid]["Designator"]
        actual.setdefault(ref, {})[pin] = b["padNet"] or None
    target = {r: b["nets"] for r, b in parts.items()}
    if target != actual:
        raise ValueError(
            "积木与 PCB 逐脚网络不一致 "
            + str([r for r in target if target[r] != actual.get(r)][:6])
        )
    result = board_review.review(dest)
    if result["schematic_pcb_ref_delta"] or result["power_review"]:
        raise ValueError("原理图位号或电源复核存在阻断项")
    result["routing"] = events
    return result
