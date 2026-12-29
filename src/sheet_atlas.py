"""把同一工程的原生矢量预览和 CLI 回读装入可离线检索的单文件看图页。"""

import base64
import hashlib
import json
import re
from collections import Counter
from html import escape
from pathlib import Path

from native_checks import name, number, require
from symbol_strokes import SVG, _plain, _scalar, _tree

KINDS = frozenset(
    [
        "svg",
        "g",
        "style",
        "defs",
        "pattern",
        "path",
        "mask",
        "rect",
        "image",
        "line",
        "polyline",
        "text",
        "tspan",
        "ellipse",
        "circle",
        "polygon",
    ]
)


def _vector(blob):
    doc, parent = _tree(blob)
    box = [_scalar(v) for v in doc.get("viewBox", "").split()]
    require(len(box) == 4 and min(box[2:]) > 0, "预览缺少边界")
    pins = {}
    for node in doc.iter():
        require(
            node.tag.startswith(SVG) and node.tag[len(SVG) :] in KINDS,
            "预览含不支持的标签",
        )
        if node.tag == SVG + "style":
            require(
                not re.search(r"@|url\s*\(|\\", node.text or "", flags=re.IGNORECASE),
                "预览样式必须自包含",
            )
        for key, value in node.attrib.items():
            if key.split("}")[-1] in ("href", "src"):
                require(
                    value.startswith("#")
                    or (
                        node.tag == SVG + "image"
                        and re.fullmatch(
                            r"data:image/png;base64,[A-Za-z0-9+/=\s]+", value
                        )
                    ),
                    "不能嵌入外链或活动内容",
                )
            if key == "style":
                rest = re.sub(r"url\(#[\w.-]+\)", "", value)
                require(
                    not re.search(r"@|url\s*\(|\\", rest, flags=re.IGNORECASE),
                    "不支持外部样式",
                )
        if node.get("c_partid") != "part_pin":
            continue
        pin = name(node.get("id"), "引脚标识")
        require(pin not in pins, "预览引脚重复")
        bars = [
            b for b in node if b.tag == SVG + "path" and b.get("class") == "pin-bar"
        ]
        require(len(bars) == 1, "无法识别引脚线")
        cur = bars[0]
        while cur in parent:
            _plain(cur)
            cur = parent[cur]
        d = bars[0].get("d", "").replace(",", " ").split()
        require(
            len(d) >= 3 and d[0] == "M" and node.get("noconnect") in ("0", "1"),
            "引脚起点或 NC 状态缺失",
        )
        pins[pin] = (_scalar(d[1]), -_scalar(d[2]), node.get("noconnect") == "1")
    _plain(doc)
    return {
        "box": box,
        "hash": hashlib.sha256(blob).hexdigest(),
        "image": base64.b64encode(blob).decode("ascii"),
    }, pins


def _index(layer):
    meta, source = _vector(layer["svg"])
    records = []
    positions = {}
    identities = {}
    claimed = set()
    x0, y0, w, h = meta["box"]

    def point(x, y):
        x = number(x, "X")
        y = number(y, "Y")
        require(x0 <= x <= x0 + w and y0 <= -y <= y0 + h, "坐标超出当前图页")
        return [round(x, 5), round(-y, 5)]

    for entry in layer["items"]:
        ref = name(entry.get("ref"), "位号")
        uid = name(entry.get("uid"), "器件图元")
        require(uid not in identities, "器件图元重复")
        positions[uid] = [point(*entry["anchor"])]
        ports = {}
        for pin in entry["pins"]:
            num, pinname, nc, x, y, pid, net = pin
            name(num, "引脚号")
            name(pid, "引脚 ID")
            require(
                pid.startswith(uid + "-") and pid not in claimed and pid in source,
                "预览引脚归属、唯一性或 ID 不匹配",
            )
            claimed.add(pid)
            sx, sy, flag = source[pid]
            xy = point(x, y)
            require(
                abs(sx - x) < 1e-4 and abs(sy - y) < 1e-4 and flag is nc,
                "预览和工程引脚读回不一致",
            )
            require(
                isinstance(net, str) and not (nc and net) and isinstance(pinname, str),
                "NC 状态或网络异常",
            )
            positions[uid].append(xy)
            ports[pid] = [num, pinname, net, nc]
        identities[uid] = [ref, ports]
        records.append([ref, uid, positions[uid], list(ports.values())])
    require(
        not {pid for pid in source if pid.split("-", 1)[0] in identities} - claimed,
        "索引遗漏了器件引脚",
    )
    return meta, identities, positions, records


def build_atlas(pages, title, version, reference="", credit=""):
    """每页提供 name、current，可选 prior 与 pairs。仅限电气事实完全相同的两版图面比较。"""
    name(title, "工程名")
    name(version, "当前版本")
    require(isinstance(pages, list) and pages, "缺少原理图预览")
    output = []
    stats = Counter()
    for page in pages:
        layer, identity, _, rows = _index(page["current"])
        prev = page.get("prior")
        prior = None
        if prev is not None:
            name(reference, "对照版本")
            require(reference != version, "两个版本名相同")
            prior, earlier, _, original = _index(prev)
            require(
                earlier == identity and prior["box"] == layer["box"],
                "两版图元、电气数据或图框不同",
            )
            mapping = {
                uid: dict(zip(earlier[uid][1], coords[1:]))
                for ref, uid, coords, pins in original
            }
            anchors = {uid: coords[0] for ref, uid, coords, pins in original}
            for row in rows:
                uid = row[1]
                row.append(
                    [anchors[uid]] + [mapping[uid][pid] for pid in identity[uid][1]]
                )
        issues = page.get("pairs", [])
        seen = set()
        for pair in issues:
            require(
                prior
                and len(pair) == 2
                and pair[0] != pair[1]
                and all(uid in identity for uid in pair)
                and tuple(sorted(pair)) not in seen,
                "对照目标缺失或重复",
            )
            seen.add(tuple(sorted(pair)))
        output.append(
            {
                "name": name(page["name"], "图页"),
                "current": layer,
                "prior": prior,
                "rows": rows,
                "pairs": issues,
            }
        )
        stats["pins"] += sum(len(r[3]) for r in rows)
        stats["pairs"] += len(issues)
    data = {
        "title": title,
        "version": version,
        "reference": reference,
        "pages": output,
        "credit": credit,
        "stats": {**stats, "refs": len({r[0] for p in output for r in p["rows"]})},
    }
    literal = json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    literal = (
        literal.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    )
    template = Path(__file__).with_name("sheet_atlas.html").read_text("utf8")
    js = template.split("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(js.encode("utf8")).digest()).decode(
        "ascii"
    )
    return (
        template.replace("@@DIGEST@@", digest)
        .replace("@@DATA@@", literal)
        .replace("@@TITLE@@", escape(title), 1)
    )
