"""按专业版焊盘读回数据生成 3 号层英文丝印。排针脚名随网表，保留 EN、BOOT 和串口方向。"""

from .layout import layout

MIL = 0.0254


def silk(pads, vias=()):
    cfg = layout()
    if set(pads) != set(cfg["places"]):
        raise ValueError("位号不一致")
    occupied = [(x - 2.9, y - 2.9, x + 2.9, y + 2.9) for x in (4, 61) for y in (4, 36)]
    occupied[-1] = (58.9, 33.9, 63.1, 38.1)
    for v in vias:
        x, y = v["centerX"] * MIL, v["centerY"] * MIL
        r = v["viaDiameter"] * MIL / 2
        occupied.append((x - r, y - r, x + r, y + r))
    labels = []
    refs = {}
    for name, items in pads.items():
        corners = []
        for _, _, x, y, theta, (_, w, h, *_), layer in items:
            if layer == 12 and w < 5:
                w /= MIL
            if round(theta / 90) % 2:
                w, h = h, w
            corners.extend(
                [
                    ((x - w / 2) * MIL, (y - h / 2) * MIL),
                    ((x + w / 2) * MIL, (y + h / 2) * MIL),
                ]
            )
        xx, yy = zip(*corners)
        gap = 0.58 if name.startswith(("J", "SW", "U")) else 0.35
        occupied.append(
            (
                0 if name == "J1" else min(xx) - gap,
                min(yy) - gap,
                max(xx) + gap,
                max(yy) + gap,
            )
        )

    def add(text, x, y, size=48, vertical=False, ref=False, drift=0):
        h = size * MIL
        w = h * (0.72 * len(text) + 0.05)
        dx, dy = (h / 2, w / 2) if vertical else (w / 2, h / 2)
        for i in range(drift + 1):
            for u, v in sorted(
                (
                    (u, v)
                    for u in range(-i, i + 1)
                    for v in range(-i, i + 1)
                    if max(abs(u), abs(v)) == i
                ),
                key=lambda p: p[0] ** 2 + p[1] ** 2,
            ):
                a, b = x + u * 0.25, y + v * 0.25
                l, r, m, n = a - dx, a + dx, b - dy, b + dy
                if min(l, m, cfg["w"] - r, cfg["h"] - n) < 0.48:
                    continue
                if any(
                    l < X + 0.19 and r > A - 0.19 and m < Y + 0.19 and n > B - 0.19
                    for A, B, X, Y in occupied
                ):
                    continue
                occupied.append((l, m, r, n))
                item = [
                    text,
                    round((r if vertical else l) / MIL, 3),
                    round(m / MIL, 3),
                    90 if vertical else 0,
                    size,
                ]
                if ref:
                    refs[text] = item
                else:
                    labels.append(item)
                return
        raise ValueError((text, x, y))

    for key in ("J2", "J3", "J4"):
        for num, net, x, y, *_ in pads[key]:
            text = {"GND": "G", "RXD0": "RX", "TXD0": "TX"}.get(
                net, net.removeprefix("IO")
            )
            sep = 1.85 + (0.72 * len(text) + 0.05) * 24 * MIL
            if key == "J2":
                add(text, x * MIL, y * MIL + sep, vertical=True, drift=4)
            elif key == "J4" and net == "3V3":
                add(text, x * MIL, 7.45)
            else:
                add(text, x * MIL, 38.87 if key == "J3" else 1.13)
    for text, x, y, size in [
        ("ESP32  /  32E", 26.8, 28.3, 78),
        ("DEVKIT     A01", 26.8, 25.5, 50),
        ("5V ONLY", 4.2, 26.2, 48),
        ("EN", 9, 33.45, 55),
        ("BOOT", 9, 6.6, 55),
        ("IO18", 25.8, 23.9, 48),
        ("UART 3V3", 32.73, 9.15, 48),
    ]:
        add(text, x, y, size, drift=9)
    centers = {
        "J1": (3, 13.85),
        "J2": (39.8, 12),
        "J3": (13, 36.51),
        "J4": (13, 3.49),
        "SW1": (13.6, 30.4),
        "SW2": (13.6, 9.6),
        "U1": (43, 20),
        "D3": (22.5, 22.1),
        "R7": (22.5, 19.7),
        "C5": (54.85, 34.1),
        "C4": (57.5, 34.1),
        "C3": (39.4, 28.75),
        "R6": (39.4, 26.5),
    }
    for key, (x, y, _) in cfg["places"].items():
        if key == "C6":
            add(key, 63.91, 35.1, vertical=True, ref=True)
            continue
        add(key, *centers.get(key, (x, y)), ref=True, drift=25)
    return dict(refs=refs, labels=labels)
