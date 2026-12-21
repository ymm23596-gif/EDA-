"""总线配置及试产计划。排程与切料提供可复现的启发式解。"""

from collections import Counter, defaultdict

from bench_tables import table
from engineering import fields, ident, integer, require, seq, unique


def i2c(d):
    fields(d, "devices candidates", "excluded")
    devices = d["devices"]
    require(
        isinstance(devices, dict) and 0 < len(devices) <= 512,
        "需提供同一总线的器件地址",
    )
    exclude = d.get("excluded", [])
    blocked = (
        {integer(v, 0, 127) for v in seq(exclude, 128)} if exclude != [] else set()
    )
    require(len(blocked) == len(exclude), "排除地址重复")
    used = defaultdict(list)
    words = []
    for k, v in devices.items():
        addr = integer(v, 0, 127)
        used[addr].append(ident(k))
        words.append([k, addr, f"0x{addr * 2:02X}", f"0x{addr * 2 + 1:02X}"])
    choices = [integer(v, 0, 127) for v in seq(d["candidates"], 128)]
    require(len(set(choices)) == len(choices), "地址候选重复")
    return {
        "bytes": table("七位地址编码", "器件 地址十进制 写字节 读字节", words),
        "collision": table(
            "同址或使用指定禁用地址" if blocked else "同一总线地址冲突",
            "地址 器件",
            [
                [k, " / ".join(v) + ("（指定禁用）" if k in blocked else "")]
                for k, v in used.items()
                if len(v) > 1 or k in blocked
            ],
        ),
        "free": table(
            "仅在给定候选内查占用，需另核器件支持范围",
            "候选 地址十六进制 占用状态",
            [
                [
                    x,
                    f"0x{x:02X}",
                    "指定禁用" if x in blocked else "已占用" if x in used else "未占用",
                ]
                for x in choices
            ],
        ),
    }


def cuts(d):
    fields(d, "stock_mm kerf_mm lengths_mm", "remnants_mm")
    stock = integer(d["stock_mm"], 1, 10**9)
    kerf = integer(d["kerf_mm"], 0, stock - 1)
    sizes = [integer(x, 1, stock - kerf) for x in seq(d["lengths_mm"], 1024)]
    remnants = d.get("remnants_mm", [])
    offcuts = (
        [integer(x, 1, stock) for x in seq(remnants, 1024)] if remnants != [] else []
    )
    leftover = offcuts.copy()
    plan = []
    for i, part in sorted(enumerate(sizes, 1), key=lambda item: -item[1]):
        cost = part + kerf
        index = next((j for j, v in enumerate(leftover) if v >= cost), len(leftover))
        if offcuts:
            index = min(
                (j for j, v in enumerate(leftover) if v >= cost),
                key=lambda j: (j >= len(offcuts), leftover[j], j),
                default=len(leftover),
            )
        if index == len(leftover):
            leftover.append(stock)
        leftover[index] -= cost
        plan.append([i, part, index + 1, leftover[index]])
    demand = sum(sizes) + len(sizes) * kerf
    if offcuts:
        new_count = len(leftover) - len(offcuts)
        return {
            "plan": table(
                "优先消耗已有余料，同类选择能容纳的最短剩余段",
                "原序号 净长mm 原料号 切后余量mm",
                plan,
            ),
            "scraps": table(
                "按原料号追溯余料",
                "原料号 来源 初长mm 剩余mm",
                [
                    [
                        i + 1,
                        "旧料" if i < len(offcuts) else "新料",
                        offcuts[i] if i < len(offcuts) else stock,
                        v,
                    ]
                    for i, v in enumerate(leftover)
                ],
            ),
            "usage": table(
                "按总长估算新料下界，未证明最优",
                "新料下界 计划新料根数 总切损mm 总剩余mm 原有余料mm",
                [
                    [
                        max(0, (demand - sum(offcuts) + stock - 1) // stock),
                        new_count,
                        kerf * len(sizes),
                        sum(leftover),
                        sum(offcuts),
                    ]
                ],
            ),
        }
    return {
        "plan": table(
            "长件优先，逐件扣一次切损", "原序号 净长mm 原料号 切后余量mm", plan
        ),
        "scraps": table("余料清单", "原料号 剩余mm", enumerate(leftover, 1)),
        "usage": table(
            "等长原料，按总长度估算下界",
            "下界根数 计划根数 总切损mm 总剩余mm 净利用率%",
            [
                [
                    (demand + stock - 1) // stock,
                    len(leftover),
                    kerf * len(sizes),
                    sum(leftover),
                    sum(sizes) * 100 / (stock * len(leftover)),
                ]
            ],
        ),
    }


def feeders(d):
    fields(d, "before after", "no_reuse")
    for m in (d["before"], d["after"]):
        require(isinstance(m, dict) and len(m) <= 512, "需要站位到料号的映射")
        for k, v in m.items():
            ident(k)
            ident(v)
    before, after = d["before"], d["after"]
    require(before or after, "缺少站位")
    deny = d.get("no_reuse", [])
    deny = set(unique(deny)) if deny != [] else set()
    require(deny <= before.keys(), "受限站位未登记")
    actions = []
    for k in sorted(before.keys() | after.keys()):
        a, b = before.get(k), after.get(k)
        status = "保留" if a == b else "换料" if a and b else "新增" if b else "撤下"
        if k in deny:
            status = "隔离并换盘" if b else "隔离撤下"
        actions.append([k, a, b, status])
    releases = defaultdict(list)
    for k, a, b, _ in actions:
        if a and a != b and k not in deny:
            releases[a].append(k)
    reuse = []
    need = Counter()
    for k, a, b, _ in actions:
        if b and (a != b or k in deny):
            if releases[b]:
                reuse.append([b, releases[b].pop(), k])
            else:
                need[b] += 1
    return {
        "changes": table("换线前后比对", "站位 原料号 新料号 操作", actions),
        "reuse": table("同料号转位候选，实际料带需核对", "料号 来源 目标", reuse),
        "extra": table("去掉复用候选后的新增料盘", "料号 数量", sorted(need.items())),
    }


def schedule(d):
    fields(d, "jobs_s stations budget_s", "setup_s")
    count = integer(d["stations"], 1, 64)
    budget = integer(d["budget_s"], 1, 10**12)
    jobs = d["jobs_s"]
    require(isinstance(jobs, dict) and 0 < len(jobs) <= 2048, "需要任务到时长的映射")
    setup = integer(d.get("setup_s", 0), 0, 10**9)
    loads = [0] * count
    plan = []
    for seconds, name in sorted(
        [(-integer(s, 1, 10**9), ident(k)) for k, s in jobs.items()]
    ):
        i = loads.index(min(loads))
        loads[i] += setup
        plan.append([name, i + 1, loads[i], loads[i] - seconds])
        loads[i] -= seconds
    lower = max(max(jobs.values()) + setup, (sum(loads) + count - 1) // count)
    return {
        "timeline": table(
            f"每次测试前准备 {setup} 秒，列出测试起止时间"
            if setup
            else "相同工位，长任务优先，不含换型时间",
            "任务 工位 开始s 结束s",
            plan,
        ),
        "load": table(
            "工位负载",
            "工位 占用s 预算余量s",
            [[i, v, budget - v] for i, v in enumerate(loads, 1)],
        ),
        "span": table(
            "不拆分任务的排程",
            "下界s 完成s 预算余量s 平均利用率%",
            [
                [
                    lower,
                    max(loads),
                    budget - max(loads),
                    sum(loads) * 100 / (count * max(loads)),
                ]
            ],
        ),
    }


def defects(d):
    fields(d, "serials events", "target_pct")
    units = unique(d["serials"])
    issues = defaultdict(Counter)
    totals = Counter()
    indexed = set(units)
    for item in seq(d["events"], 4096) if d["events"] != [] else []:
        fields(item, "serial code")
        s, k = ident(item["serial"]), ident(item["code"])
        require(s in indexed, "事件板号未登记 " + s)
        issues[s][k] += 1
        totals[k] += 1
    target = integer(d.get("target_pct", 100), 1, 100)
    pareto = []
    cutoff = None
    seen = 0
    for k, n in sorted(totals.items(), key=lambda p: (-p[1], p[0])):
        if cutoff is None and 100 * (seen + n) >= target * len(d["events"]):
            cutoff = n
        seen += n
        pareto.append(
            [k, n, sum(k in issues[s] for s in issues), 100 * seen / len(d["events"])]
        )
    suffix = ""
    if "target_pct" in d:
        suffix = f" 优先覆盖{target}%（含并列）"
        for row in pareto:
            row.append("优先" if row[1] >= cutoff else "其余")
    return {
        "pareto": table(
            "按事件数降序，板数按序列号去重",
            "缺陷 事件数 板数 累计事件占比%" + suffix,
            pareto,
        ),
        "repeat": table(
            "同板同类重复记录",
            "板号 代码 次数",
            [[s, k, n] for s, m in issues.items() for k, n in m.items() if n > 1],
        ),
        "rate": table(
            "仅统计已登记事件，不推定无记录板合格",
            "登记板数 有事件板数 受影响占比%",
            [[len(units), len(issues), 100 * len(issues) / len(units)]],
        ),
    }


FACTORY = {
    "G14": ("I²C 地址规划", i2c, "bytes collision free"),
    "G15": ("线材下料", cuts, "plan scraps usage"),
    "G16": ("贴片换料", feeders, "changes reuse extra"),
    "G17": ("测试工位排程", schedule, "timeline load span"),
    "G18": ("缺陷统计", defects, "pareto repeat rate"),
}
