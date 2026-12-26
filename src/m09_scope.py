"""依据当前 M09 正文计算分级检查范围。"""

from m01 import ROOT

# 编号对应模块正文的组内顺序。L1 复核三个组的核心项目。
CORE = {
    1: {1, 2, 3, 4, 5, 6, 7, 10},
    3: {1, 2, 3, 4, 6, 9, 10, 11, 13},
    4: {1, 2, 3, 9},
}
NOTICE = "DRC 清零后仍须复核回流、拓扑、散热和 EMC。执行 M03 至 M08 和适用专项检查、人工复查、可用时的仿真和打样测试，L2/L3 用 K25 验证矩阵补证。"


def catalog():
    body = (ROOT / "modules/M09.md").read_text(encoding="utf-8")
    groups = {}
    for g, icon in enumerate("①②③④⑤", 1):
        row = next(
            line.strip() for line in body.splitlines() if line.strip().startswith(icon)
        )
        title, items = row[1:].split("：", 1)
        for i, item in enumerate(items.rstrip("。").split("｜"), 1):
            groups[f"{g}.{i}"] = (title, item)
    line = next(line for line in body.splitlines() if line.startswith("4.现象"))
    hints = dict(
        pair.split("→", 1) for pair in line.split("：", 1)[1].rstrip("。").split("｜")
    )
    return groups, hints


def keys(level):
    items = catalog()[0]
    if level == "L1":
        return {
            k
            for k in items
            if int(k.split(".")[1]) in CORE.get(int(k.split(".")[0]), set())
        }
    if level not in ("L2", "L3"):
        raise ValueError("缺少审查等级")
    return set(items)


def complete(review, level=None):
    checks = review.get("checks")
    if not isinstance(checks, dict) or not checks:
        return False
    scope = review.get("rigor_level")
    if level is not None and scope is not None and level != scope:
        return False
    if scope is not None and scope not in ("L1", "L2", "L3"):
        return False
    if set(checks) != keys(level or scope or "L2") and not (level=="L1" and scope is None and set(checks)==keys("L2")):
        return False
    for k, item in checks.items():
        if not isinstance(item, dict) or not item.get("evidence"):
            return False
        if item.get("status") == "pass":
            continue
        if (
            item.get("status") != "na"
            or k not in {"2.2", "3.8", "3.12", "4.5", "4.7", "5.4", "5.6"}
            or not isinstance(item.get("reason"), str)
            or not item["reason"].strip()
            or k == "4.7"
            and review.get("high_voltage") is True
        ):
            return False
    return True
