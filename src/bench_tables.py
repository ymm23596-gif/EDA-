"""工作台表格契约及通用输入验证。"""

from engineering import num, require, seq


def table(title, columns, rows):
    cols = columns.split()
    rows = [list(row) for row in rows]
    require(all(len(row) == len(cols) for row in rows), "表格列数不匹配")
    return {"title": title, "columns": cols, "rows": rows}


def numbers(values, low=-1e15, high=1e15, limit=512):
    return [num(item, low, high) for item in seq(values, limit)]


def pairs(items):
    result = []
    for row in seq(items, 4096):
        require(len(seq(row, 2)) == 2, "每行需要两个数值")
        result.append(numbers(row))
    return result
