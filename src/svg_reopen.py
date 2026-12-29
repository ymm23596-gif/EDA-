"""只读核对同一图页两次专业版 SVG 预览，不把动态 ID 当成设计改动。"""

import hashlib
import re
from collections import Counter

from native_checks import require
from symbol_strokes import SVG, _scalar, _tree

COORDS = frozenset(
    [
        "x",
        "y",
        "x1",
        "x2",
        "y1",
        "y2",
        "cx",
        "cy",
        "rx",
        "ry",
        "d",
        "points",
        "transform",
        "dx",
        "dy",
    ]
)
DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")
TOKEN = re.compile("[0-9a-f]{16}")


def _precision(a, b):
    """只容许浮点尾差。路径命令、参数数量和分隔符必须逐项一致。"""
    if DECIMAL.sub("@", a) != DECIMAL.sub("@", b):
        return None
    first = DECIMAL.findall(a)
    second = DECIMAL.findall(b)
    if not first or len(first) != len(second):
        return None
    diff = max(abs(_scalar(u) - _scalar(v)) for u, v in zip(first, second))
    return diff if diff <= 1e-8 else None


def compare_previews(first, second, *, stable_ids):
    """stable_ids 应含原生图页全部图元和引脚 ID，调用方负责传入同一画布的两份预览。"""
    require(
        isinstance(stable_ids, (list, tuple, set, frozenset))
        and stable_ids
        and all(isinstance(k, str) and k for k in stable_ids),
        "未绑定原生图元 ID",
    )
    stable = set(stable_ids)
    a, _ = _tree(first)
    b, _ = _tree(second)
    left = list(a.iter())
    right = list(b.iter())
    require(len(left) == len(right), "预览图元数发生变化")
    refs = set(re.findall(rb"#([0-9a-f]{16})(?![0-9a-f])", first)) | set(
        re.findall(rb"#([0-9a-f]{16})(?![0-9a-f])", second)
    )
    ids = [
        Counter(n.get("id") for n in nodes if n.get("id")) for nodes in [left, right]
    ]
    changes = Counter()
    jitter = Counter()
    worst = 0
    for i, (x, y) in enumerate(zip(left, right)):
        require(
            (x.tag, len(x), x.text, x.tail) == (y.tag, len(y), y.text, y.tail),
            "图元或文字发生变化 " + str(i),
        )
        require(x.attrib.keys() == y.attrib.keys(), "图元字段增减 " + str(i))
        for key, val in x.attrib.items():
            other = y.get(key)
            if other == val:
                continue
            if key == "id":
                require(
                    (
                        (x.tag == SVG + "text" and x.get("c_partid") == "part_attr")
                        or (x.tag == SVG + "circle" and not x.get("c_partid"))
                    )
                    and TOKEN.fullmatch(val)
                    and TOKEN.fullmatch(other)
                    and val not in stable
                    and other not in stable
                    and val.encode() not in refs
                    and other.encode() not in refs
                    and ids[0][val] == ids[1][other] == 1
                    and not ids[1][val]
                    and not ids[0][other],
                    "出现在绑定、复用或未知图元上的 ID 变化",
                )
                changes[x.tag[len(SVG) :]] += 1
            else:
                distance = _precision(val, other) if key in COORDS else None
                require(distance is not None, "预览字段发生变化 " + str(i) + " " + key)
                jitter[key] += 1
                worst = max(worst, distance)
    return {
        "elements": len(left),
        "renderer_ids": dict(changes),
        "precision": dict(jitter),
        "max_delta": worst,
        "before_sha256": hashlib.sha256(first).hexdigest(),
        "after_sha256": hashlib.sha256(second).hexdigest(),
        "release": False,
    }
