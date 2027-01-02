"""Monochrome silkscreen. Coordinates are mm from the top left."""

from math import cos, sin, pi, sqrt
from pathlib import Path


def vectors(lines):
    """An agent can supply only numeric silk segments, never arbitrary EDA objects."""
    if not isinstance(lines, list) or not 1 <= len(lines) <= 400:
        raise ValueError("请提供 1 至 400 段艺板线稿")
    for line in lines:
        if (
            not isinstance(line, list)
            or len(line) != 5
            or any(type(n) not in (int, float) for n in line)
        ):
            raise ValueError("线稿必须为五个数值")
        x, y, u, v, w = line
        if not (
            2 <= x <= 78
            and 2 <= u <= 78
            and 2 <= y <= 48
            and 2 <= v <= 48
            and 0.16 <= w <= 1.5
            and (x - u) ** 2 + (y - v) ** 2 >= 0.01
        ):
            raise ValueError("线稿坐标、宽度或长度不合规")
    return lines


def scene(kind, photo=None):
    paths = []

    def stroke(*points, width=0.22):
        for (x, y), (u, v) in zip(points, points[1:]):
            if (x, y) != (u, v):
                paths.append((x, y, u, v, width))

    def circle(x, y, r, width=0.22):
        stroke(
            *[(x + r * cos(i * pi / 36), y + r * sin(i * pi / 36)) for i in range(73)],
            width=width,
        )

    if kind == "photo":
        from PIL import Image, ImageOps
        from io import BytesIO

        path = BytesIO(photo) if isinstance(photo, bytes) else Path(photo)
        if (len(photo) if isinstance(photo, bytes) else path.stat().st_size) > 16000000:
            raise ValueError("照片超过 16 MB")
        with Image.open(path, formats=("PNG", "JPEG", "WEBP")) as im:
            if im.width * im.height > 24000000:
                raise ValueError("照片超过 2400 万像素")
            im = ImageOps.exif_transpose(im).convert("RGBA")
            bg = Image.new("RGBA", im.size, "white")
            bg.alpha_composite(im)
            gray = ImageOps.autocontrast(bg.convert("L"))
            if min(gray.size) * 100 < max(gray.size):
                raise ValueError("图片过于狭长")
            gray = ImageOps.contain(gray, (224, 140), Image.Resampling.LANCZOS)
            bw = gray.convert("1")
            w, h = bw.size
            step = min(74 / w, 44 / h)
            for j in range(h):
                start = None
                y = 25 + (j + 0.5 - h / 2) * step
                for i in range(w + 1):
                    if i < w and not bw.getpixel((i, j)):
                        if start is None:
                            start = i
                    elif start is not None:
                        stroke(
                            (40 + (start + 0.32 - w / 2) * step, y),
                            (40 + (i - 0.32 - w / 2) * step, y),
                            width=0.64 * step,
                        )
                        start = None
    elif kind == "giza":
        # Receding dunes and three separate faceted silhouettes.
        circle(57, 13, 7.4, 0.34)
        for j in range(-11, 12):
            y = j * 0.56
            dx = sqrt(6.7**2 - y * y)
            stroke((57 - dx, 13 + y), (57 + dx, 13 + y), width=0.16 + (11 - j) * 0.009)
        for x, y, r in [
            (9, 13, 1),
            (17, 9, 0.55),
            (40, 7, 1.15),
            (70, 9, 0.75),
            (46, 15, 0.65),
        ]:
            stroke((x - r, y), (x + r, y))
            stroke((x, y - r), (x, y + r))
        for x, y, w, h in [(25, 10, 19, 26), (55, 23, 10, 14), (71, 30, 5, 8)]:
            base = y + h
            stroke((x - w, base), (x, y), (x + w, base), (x - w, base), width=0.36)
            stroke((x, y), (x + 0.32 * w, base), width=0.32)
            for i in range(1, int(h)):
                t = i / h
                stroke((x + 0.32 * w * t, y + i), (x + w * t, y + i), width=0.35)
                if i % 4 == 0:
                    stroke((x - w * t, y + i), (x - 0.65 * w * t, y + i), width=0.18)
        for i in range(6):
            stroke(
                *[
                    (5 + j, 39.8 + i * 0.85 + 1.15 * sin(j * 0.115 + i * 0.24))
                    for j in range(71)
                ],
                width=0.22,
            )
    elif kind == "orbit":
        circle(40, 25, 14, 0.36)
        for j in range(5):
            stroke(
                *[
                    (
                        40 + 27 * cos(i * pi / 72),
                        25
                        + 5 * sin(i * pi / 72)
                        + 0.3 * 27 * cos(i * pi / 72)
                        + j * 0.7,
                    )
                    for i in range(145)
                ]
            )
        for x, y, r in [(12, 10, 2), (66, 13, 3), (21, 37, 1), (70, 40, 1.4)]:
            circle(x, y, r)
    else:
        raise ValueError("请提供照片，或描述金字塔、行星等已支持主题")
    if not paths:
        raise ValueError("画面没有可转印的前景")
    stroke((2, 2), (78, 2), (78, 48), (2, 48), (2, 2), width=0.3)
    return paths


def proof(paths, dest):
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (1280, 800), "#092f32")
    pen = ImageDraw.Draw(im)
    for x, y, u, v, w in paths:
        pen.line(
            tuple(round(a * 16) for a in (x, y, u, v)),
            fill="#fff2cf",
            width=max(2, round(w * 16)),
        )
    im.save(dest)
