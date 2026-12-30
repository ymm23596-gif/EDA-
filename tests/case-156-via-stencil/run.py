import hashlib
import json
import math
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from footprint_geometry import construct
from land_review_cli import generate
from placed_copper import bind
from via_stencil import examine


def pack(rows):
    return "\n".join(
        json.dumps({"type": k, "id": i}) + "||" + json.dumps(v) + "|"
        for k, i, v in rows
    ).rstrip("|")


def box(x, y, w, h):
    x0, y0 = x - w / 2, y - h / 2
    return [x0, y0, "L", x0 + w, y0, x0 + w, y0 + h, x0, y0 + h, x0, y0]


def source():
    # 两面同轴、非零封装原点。底面先做局部镜像，再随器件旋转。
    raw = [("DOCHEAD", None, {"docType": "PCB", "uuid": "A"})]
    data = []
    components = []
    masks = []
    vias = []
    fp = [
        ("DOCHEAD", None, {"docType": "FOOTPRINT", "uuid": "P"}),
        ("CANVAS", None, {"originX": 10, "originY": 20}),
        (
            "PAD",
            "p",
            {
                "num": "N",
                "layerId": 1,
                "centerX": 10,
                "centerY": 30,
                "padAngle": 0,
                "hole": None,
                "defaultPad": {
                    "padType": "RECT",
                    "width": 24,
                    "height": 16,
                    "radius": 0,
                },
            },
        ),
        (
            "FILL",
            "a",
            {"layerId": 7, "fillStyle": "SOLID", "path": [box(8, 30, 16, 12)]},
        ),
        (
            "FILL",
            "b",
            {"layerId": 7, "fillStyle": "SOLID", "path": [box(12, 30, 16, 12)]},
        ),
    ]
    for i, side in enumerate([1, 2]):
        cid = "c" + str(i)
        ref = "X" + str(i + 1)
        x = 110 if side == 1 else 90
        raw += [
            ("COMPONENT", cid, {"x": x, "y": 100, "angle": 90, "layerId": side}),
            ("ATTR", "a" + cid, {"parentId": cid, "key": "Designator", "value": ref}),
            ("PAD_NET", json.dumps(["PAD_NET", cid, "N", "p"]), {"padNet": "TEST"}),
        ]
        if side == 1:
            raw.append(
                ("ATTR", "f" + cid, {"parentId": cid, "key": "Footprint", "value": "P"})
            )
        p = [
            "N",
            "TEST",
            side,
            100,
            100,
            90,
            ["RECT", 24, 16, 0],
            cid + "p",
            None,
            True,
            0,
            0,
        ]
        components.append([cid, ref, "P"])
        data.append([ref, "P", cid, x, 100, side, 90, [p]])
        mask = {"topPasteMask": -999, "bottomPasteMask": 0}
        masks.append([ref, cid, cid + "p", "TEST", side, 100, 100, p[6], mask, [], 0])
    for i, (x, y) in enumerate(
        [(100, 100), (108, 104), (112, 95), (114, 107), (120, 100)]
    ):
        key = "v" + str(i)
        net = "TEST" if i != 1 else "ALT"
        raw.append(
            (
                "VIA",
                key,
                {
                    "centerX": x,
                    "centerY": y,
                    "netName": net,
                    "viaType": "NORMAL",
                    "holeDiameter": 8,
                    "viaDiameter": 14,
                },
            )
        )
        vias.append([key, net, x, y, 8, 14, 0, None])
    return {
        "document": pack(raw),
        "placed": data,
        "components": components,
        "masks": masks,
        "vias": vias,
        "libraries": [["P", pack(fp)]],
    }


def measure(d):
    m = bind(d["document"], "A", d["placed"], d["components"], d["masks"], d["vias"])
    return examine(construct(m, dict(d["libraries"])))


def reject(fn):
    global bad
    try:
        fn()
    except (ValueError, KeyError):
        bad += 1
    else:
        raise AssertionError("应拒绝异常回执")


bad = 0
s = source()
result = measure(s)
assert result["contact"] == {"via": 2, "pad": 2, "ref": 2, "pairs": 4}
assert result["both_sides"] == 2 and result["different_named_nets"] == 2
assert result["missing_footprint_attributes"] == ["X2"] and not result["release"]
assert (
    result["categories"]["hole_margin"]["pairs"] == 2
    and result["categories"]["ring_only"]["pairs"] == 2
)
assert result["stencil_counts"] == {"independent": 1, "combined_review": 1}
assert all(
    math.isclose(m["union_area_mil2"], 240) and math.isclose(m["repeated_mil2"], 144)
    for m in result["stencil"]
)
for key, i, j, val in [
    ("components", 0, 2, "other"),
    ("components", 0, 0, "c1"),
    ("placed", 1, 3, 105),
    ("placed", 1, 6, -90),
    ("masks", 0, 2, "ghost"),
    ("masks", 1, 5, 110),
    ("masks", 1, 4, 1),
    ("vias", 0, 1, "other"),
    ("vias", 1, 4, 0),
    ("vias", 0, 2, 100.1),
    ("vias", 4, 4, 7.99),
    ("vias", 2, 6, True),
]:
    trial = deepcopy(s)
    trial[key][i][j] = val
    reject(lambda trial=trial: measure(trial))
for key in ["vias", "placed", "masks", "components", "libraries"]:
    trial = deepcopy(s)
    trial[key].pop()
    reject(lambda trial=trial: measure(trial))
with tempfile.TemporaryDirectory(dir=CASE) as tmp:
    d = Path(tmp)
    obj = {
        "schema": "land-review/1",
        "version": "example",
        "pcb": "A",
        "unit": "mil",
        "counts": {"components": 2, "pads": 2, "vias": 5, "libraries": 1},
        "source": {},
    }
    for k, v in s.items():
        f = d / (k + (".txt" if k == "document" else ".json"))
        f.write_text(v if k == "document" else json.dumps(v), encoding="utf8")
        obj["source"][k] = {
            "file": f.name,
            "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
        }
    manifest = d / "input.json"
    manifest.write_text(json.dumps(obj), encoding="utf8")
    p = generate(manifest)
    assert p["comparison"]["same_classification"] and not (d / "out.json").exists()
    assert (
        generate(manifest, "out.json")
        == json.loads((d / "out.json").read_text("utf8"))
        == p
    )
    reject(lambda: generate(manifest, "out.json"))
    reject(lambda: generate(manifest, "../escape.json"))
    (d / "masks.json").write_text("[]", encoding="utf8")
    reject(lambda: generate(manifest, "new.json"))
    assert not (d / "new.json").exists()
assert bad == 20
print(json.dumps({"passed": True, "rejected": bad, "release": False}))
