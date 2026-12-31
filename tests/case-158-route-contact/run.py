import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from shapely.geometry import Point, box

from route_contact import Piece, centers, solve
from trace_review_cli import pair_rows

pad = ("PAD", "p")
end = ("PAD", "q")
via = ("VIA", "hole")
land = Point(0, 0).buffer(6)
bores = {via: Point(0, 0).buffer(3)}
depth = centers(
    [
        (1, "copper", 2),
        (365, "dielectric", 8),
        (15, "copper", 2),
        (366, "dielectric", 18),
        (2, "copper", 2),
    ]
)
assert depth == {1: 1, 15: 11, 2: 31}
a = Piece(pad, 1, box(-15, -1, -5, 1))
b = Piece(end, 15, box(5, -1, 15, 1))
rings = [Piece(via, l, land) for l in depth]


def check(items, drill=bores, erosion=0):
    return solve(items, drill, [pad, end], depth, erosion=erosion)


q = check([a, b, *rings])
assert q["pad_path"] and q["components"] == 1 and not q["release"]
assert q["barrels"][0]["layers"] == [1, 15] and q["barrels"][0]["travel_mil"] == 10
assert q["barrels"][0]["outer_reach_mil"] == [0, 20]
assert not check([a, b], {})["pad_path"]
# 收缩后丧失接触，不可把名义微小交叠解释为有制造裕量。
weak = Piece(end, 15, box(5.9, -1, 15, 1))
assert (
    check([a, weak, *rings])["pad_path"]
    and not check([a, weak, *rings], erosion=0.15)["pad_path"]
)
for x in (6, 6.001):
    assert not check([a, Piece(end, 15, box(x, -1, 15, 1)), *rings])["pad_path"]
extra = Piece(("LINE", "f"), 2, box(5, -1, 12, 1))
q = check([a, b, *rings, extra])
assert q["barrels"][0]["layers"] == [1, 15, 2] and "travel_mil" not in q["barrels"][0]
q = check([a, b, *rings, Piece(("LINE", "f"), 1, box(0, 0, 1, 1))])
assert q["vanished"] == [["LINE", "f", 1]] and q["pad_path"]
q = check([a, b, *rings, Piece(("LINE", "f"), 2, box(9, 0, 15, 1))])
assert q["floating_components"] == 1 and q["components"] == 2 and q["pad_path"]
# 同一个线段在钻孔后可有两个铜片，移除孔壁连接后不能直接按 ID 并入同一根。
from route_contact import _components, _fragments

chips, _ = _fragments([Piece(("LINE", "split"), 1, box(-8, -1, 8, 1))], bores, 0)
assert len(_components(chips, {})[0]) == 2
# 同一平面，两段线按物理宽度触接。间距为零的边界相触不可放行。
joint = [
    Piece(end, 1, box(5, -1, 15, 1)),
    a,
    Piece(("LINE", "x"), 1, box(-7, -1, 0, 1)),
]
for x, expect in [(-1, True), (0, False), (1, False)]:
    assert (
        check([*joint, Piece(("LINE", "y"), 1, box(x, -1, 9, 1))], {})["pad_path"]
        is expect
    )
rejected = 0


def reject(fn):
    global rejected
    try:
        fn()
    except ValueError:
        rejected += 1
    else:
        raise AssertionError("无效输入未被拒绝")


reject(lambda: check([a, b, *rings[:-1]]))
reject(lambda: check([a, b, *rings], {via: land}))
reject(lambda: check([a, b, a, *rings]))
reject(lambda: check([a, b, *rings], erosion=-0.1))
reject(lambda: check([a, b, *rings, Piece(pad, 2, box(1, 1, 2, 2))]))
reject(lambda: solve([a, b, *rings], bores, [pad, pad], depth))
reject(lambda: centers([(1, "copper", 0), (2, "copper", 1)]))
reject(lambda: centers([(1, "copper", 1), (2, "copper", float("nan"))]))
pair = [
    {"net": n, "length_mil": q, "via_span_sum_mil": v, "line_sum_only": True}
    for n, q, v in [("A", 40, 20), ("a", 45, 10), ("T", 30, None)]
]
q = pair_rows(pair, [["pair", "A", "a"]], 5)[0]
assert (
    q["line_sum_delta_mil"] == 5
    and q["via_span_delta_mil"] == 10
    and q["above_screen"] is False
)
assert pair_rows(pair, [["pair", "T", "a"]], 5)[0]["above_screen"] is None
reject(lambda: pair_rows(pair, [["grp", "A", "a"], ["other", "a", "T"]], 5))
reject(lambda: pair_rows(pair, [["grp", "A", "A"]], 5))
reject(lambda: pair_rows(pair, [["grp", "A", "a"]], True))
print(json.dumps({"passed": True, "rejected": rejected, "release": False}))
