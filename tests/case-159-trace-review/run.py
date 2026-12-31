import hashlib
import json
import sys
import tempfile
from pathlib import Path

CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(CASE.parents[1] / "src"))
from trace_review_cli import generate


def stream(rows):
    return "\n".join(
        json.dumps({"type": k, "id": i}) + "||" + json.dumps(d) + "|"
        for k, i, d in rows
    )


def path(x, y, w, h):
    return [x, y, "L", x + w, y, x + w, y + h, x, y + h, x, y]


def make(folder, *, gap=1, broken=False, via=False, missing=False):
    def save(k, v):
        f = folder / (k + (".txt" if k == "document" else ".json"))
        f.write_text(v if k == "document" else json.dumps(v), encoding="utf8")
        return {"file": f.name, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}

    rows = [("DOCHEAD", None, {"docType": "PCB", "uuid": "board"})]
    layers = []
    for i, (id_, kind, t) in enumerate(
        [(1, "copper", 1), (77, "dielectric", 18), (2, "copper", 1)]
    ):
        layers.append({"layerId": id_, "kind": kind, "thickness": t, "zIndex": i})
        rows.append(
            (
                "LAYER_PHYS",
                json.dumps(["LAYER_PHYS", id_]),
                {"zIndex": i, "thickness": t},
            )
        )
    shape = ["RECT", 4, 4, 0]
    lib = stream(
        [
            ("DOCHEAD", None, {"docType": "FOOTPRINT", "uuid": "F"}),
            ("CANVAS", None, {"originX": 0, "originY": 0}),
            (
                "PAD",
                "k",
                {
                    "layerId": 1,
                    "num": "1",
                    "centerX": 0,
                    "centerY": 0,
                    "padAngle": 0,
                    "defaultPad": {
                        "padType": "RECT",
                        "width": 4,
                        "height": 4,
                        "radius": 0,
                    },
                },
            ),
        ]
    )
    placed = []
    live = []
    masks = []
    for i, (x, y, net) in enumerate(
        [(0, 0, "P"), (20, 0, "P"), (0, 20, "N"), (20, 20, "N")]
    ):
        c = "d" + str(i)
        ref = "J" + str(i + 1)
        pid = c + "k"
        rows.extend(
            [
                ("COMPONENT", c, {"x": x, "y": y, "layerId": 1, "angle": 0}),
                ("ATTR", "a" + c, {"parentId": c, "key": "Designator", "value": ref}),
                ("PAD_NET", json.dumps(["PAD_NET", c, "1", "k"]), {"padNet": net}),
            ]
        )
        placed.append(
            [
                ref,
                "F",
                c,
                x,
                y,
                1,
                0,
                [["1", net, 1, x, y, 0, shape, pid, None, True, 0, 0]],
            ]
        )
        live.append([c, ref, "F"])
        masks.append([ref, c, pid, net, 1, x, y, shape, None, [], 0])
    obs = []
    for i, (x, y, X, Y) in enumerate(
        [(0, 0, 5, 0), (5, 0, 10, 0), (5, 0, 5.4, 0.3), (10 + gap, 0, 19 + gap, 0)]
    ):
        uid = "l" + str(i)
        rows.append(
            (
                "LINE",
                uid,
                {
                    "startX": x,
                    "startY": y,
                    "endX": X,
                    "endY": Y,
                    "layerId": 1,
                    "width": 2,
                    "netName": "P",
                    "locked": False,
                },
            )
        )
        obs.append([uid, "P", 1, x, y, X, Y, 2, False])
    rows.extend(
        [
            (
                "FILL",
                "f",
                {
                    "netName": "N",
                    "layerId": 1,
                    "fillStyle": "SOLID",
                    "path": [path(0, 19, 10, 2)],
                },
            ),
            (
                "POUR",
                "copper",
                {"netName": "N", "layerId": 1, "path": [path(8, 18, 13, 4)]},
            ),
            (
                "POURED",
                json.dumps(["POURED", "copper"]),
                {
                    "pourFill": [
                        {
                            "fill": True,
                            "strokeWidth": 0,
                            "path": [
                                path(0.9, 1.9, 1.1, 0.2),
                                path(1.4, 1.98, 0.04, 0.04),
                            ],
                        }
                    ]
                },
            ),
        ]
    )
    vias = []
    if via:
        rows.append(
            (
                "VIA",
                "v",
                {
                    "netName": "P",
                    "viaType": "NORMAL",
                    "centerX": 1,
                    "centerY": 0,
                    "holeDiameter": 1,
                    "viaDiameter": 2,
                    "unusedInnerLayers": [2],
                },
            )
        )
        vias.append(["v", "P", 1, 0, 1, 2, 0, None])
    bound = {
        "schema": "land-review/1",
        "version": "demo",
        "unit": "mil",
        "pcb": "board",
        "counts": {"components": 4, "pads": 4, "vias": len(vias), "libraries": 1},
        "source": {
            k: save(k, d)
            for k, d in {
                "document": stream(rows),
                "components": live,
                "placed": placed,
                "masks": masks,
                "vias": vias,
                "libraries": [["F", lib]],
            }.items()
        },
    }
    if broken:
        obs[1][3] += 0.01
    if missing:
        obs.pop()
    return {
        "schema": "trace-review/1",
        "version": "demo",
        "unit": "mil",
        "pcb": "board",
        "land": save("land", bound),
        "poured_scale": 10,
        "targets": ["P", "N"],
        "pairs": [["test", "P", "N"]],
        "screen_mil": 5,
        "stack": save("stack", {"layers": layers, "totalThickness": 20, "unit": "mil"}),
        "lengths": save("lengths", {"P": 19.5, "N": 0}),
        "lines": save("lines", {"list": obs, "links": [["l1", [["l0", "Line", "P"]]]]}),
    }


checks = 0
with tempfile.TemporaryDirectory(dir=CASE) as tmp:
    d = Path(tmp)

    def run(cfg, *, fail=False, out=None):
        global checks
        f = d / "trace.json"
        f.write_text(json.dumps(cfg), "utf8")
        try:
            r = generate(f, out)
        except ValueError:
            if not fail:
                raise
            checks += 1
            return
        assert not fail
        return r

    cfg = make(d)
    answer = run(cfg, out="review.json")
    assert answer["summary"]["nominal_pad_paths"] == 2 and not answer["release"]
    assert answer["line_check"]["checked"] == 4 and answer["line_check"]["queried"] == 1
    assert answer["pairs"][0]["line_sum_delta_mil"] is None
    n, p = answer["records"]
    assert n["length_mil"] == 0 and n["nominal"]["pad_path"] and n["line_sum_only"]
    assert p["length_gap_mil"] == 0 and p["line_sum_only"]
    detail = p["center"]["junction_lines"]
    assert len(detail) == 3 and any(
        i["id"] == "l2" and i["end_covered_by"] for i in detail
    )
    before = (d / "review.json").read_bytes()
    run(cfg, fail=True, out="review.json")
    run(cfg, fail=True, out="../out.json")
    run(cfg, fail=True, out="NUL.json")
    assert before == (d / "review.json").read_bytes()
    for k, v in [
        ("version", "older"),
        ("pcb", "different"),
        ("poured_scale", 1),
        ("targets", ["P", "P"]),
        ("reference", "P"),
        ("screen_mil", 0),
        ("unit", "mm"),
        ("stack", cfg["lengths"]),
    ]:
        run({**cfg, k: v}, fail=True)
    (d / "lines.json").write_text("{}", encoding="utf8")
    run(cfg, fail=True)
    for what in ("via", "broken", "missing"):
        run(make(d, **{what: True}), fail=True)
    disconnected = run(make(d, gap=4))["records"][1]
    assert (
        disconnected["length_gap_mil"] == 0 and not disconnected["nominal"]["pad_path"]
    )
    assert (
        disconnected["nominal"]["components"] == 2
        and disconnected["via_span_sum_mil"] is None
    )
print(json.dumps({"passed": True, "rejected": checks, "release": False}))
