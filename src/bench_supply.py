"""多板用料、库存齐套、按包装补料。一个套件按 boards 中的份数配齐。"""

from collections import defaultdict

import m23
import parts_table
from engineering import fields, ident, integer, require


def bom(board):
    fields(board, "copies", "m23 csv")
    require(("m23" in board) != ("csv" in board), "每种板只给一份 M23 或 CSV")
    if "m23" in board:
        result = m23.check(board["m23"])
        require(result["ok"], "装配表异常 " + "、".join(result["issues"][:4]))
        return board["m23"]["bom"]
    text = board["csv"]
    require(isinstance(text, str), "CSV 应为文本")
    fitted = {}
    for row in parts_table.read_bom(text.encode("utf8")).values():
        state = row["dnp"].casefold()
        if state in parts_table.SKIP:
            continue
        require(state in parts_table.FIT, "未知不装标记 " + row["ref"])
        require(row["code"], "缺少唯一料号 " + row["ref"])
        fitted[row["ref"]] = ident(row["code"])
    return fitted


def index(table, codes, label):
    require(
        isinstance(table, dict) and table.keys() == codes,
        label + " 须按合并后的全部料号逐项给出",
    )


def supply(data, selected):
    fields(data, "boards", "kits stock packs spares_per_kit")
    boards = data["boards"]
    require(isinstance(boards, dict) and 0 < len(boards) <= 128, "需要 1 至 128 种板")
    parts = defaultdict(dict)
    for name, board in boards.items():
        ident(name)
        fitted = bom(board)
        require(
            fitted and len({x.casefold() for x in fitted}) == len(fitted),
            "空板或位号大小写冲突 " + name,
        )
        integer(board["copies"], 1, 10000)
        for ref, code in fitted.items():
            parts[code].setdefault(name, []).append(ref)
    need = {
        code: sum(boards[n]["copies"] * len(refs) for n, refs in sources.items())
        for code, sources in sorted(parts.items())
    }
    spares = data.get("spares_per_kit", {})
    require(
        isinstance(spares, dict) and spares.keys() <= need.keys(),
        "备件须引用本套件已装料号",
    )
    for code, count in spares.items():
        need[code] += integer(count, 0, 10**6)
    out = {}
    if "T01" in selected:
        out["T01"] = {
            "per_kit": need,
            "sources": {
                code: {
                    n: {"copies": boards[n]["copies"], "refs": sorted(refs)}
                    for n, refs in sources.items()
                }
                for code, sources in parts.items()
            },
        }
        if spares:
            out["T01"]["spares_per_kit"] = spares
    if not selected & {"T02", "T03"}:
        return out
    stock = data.get("stock")
    index(stock, need.keys(), "库存")
    available = {}
    for code, item in stock.items():
        fields(item, "on_hand", "reserved")
        qty = integer(item["on_hand"], 0, 10**12)
        available[code] = qty - integer(item.get("reserved", 0), 0, qty)
    capacity = {k: available[k] // v for k, v in need.items()}
    maximum = min(capacity.values())
    if "T02" in selected:
        out["T02"] = {
            "max_kits": maximum,
            "bottlenecks": [k for k, v in capacity.items() if v == maximum],
            "remaining": {k: available[k] - maximum * v for k, v in need.items()},
        }
    if "T03" in selected:
        goal = integer(data.get("kits"), 1, 10**6)
        packs = data.get("packs")
        index(packs, need.keys(), "包装约束")
        plan = {}
        for code, qty in need.items():
            p = packs[code]
            fields(p, "moq multiple")
            moq = integer(p["moq"], 1, 10**9)
            step = integer(p["multiple"], 1, 10**9)
            total = qty * goal
            gap = max(0, total - available[code])
            order = ((max(gap, moq) + step - 1) // step) * step if gap else 0
            plan[code] = {
                "required": total,
                "available": available[code],
                "short": gap,
                "order": order,
                "surplus": order + available[code] - total,
            }
        out["T03"] = {"kits": goal, "plan": plan}
    return out
