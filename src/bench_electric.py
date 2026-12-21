"""低压接口与无源网络的理想化计算。各项约束由调用者提供。"""

from itertools import pairwise

from bench_tables import table
from engineering import exact, fields, ident, integer, num, pos, require


def positive(value):
    return exact(pos(value))


def nonnegative(value):
    return exact(num(value))


def named(data):
    require(isinstance(data, dict) and 0 < len(data) <= 256, "需要 1 至 256 条命名记录")
    for name, entry in data.items():
        yield ident(name), entry


def logic(d):
    fields(
        d,
        "voh_min_v vol_max_v source_ma sink_ma receivers",
        "ground_shift_mv reserve_mv",
    )
    offset = nonnegative(d.get("ground_shift_mv", 0)) / 1000
    reserve = nonnegative(d.get("reserve_mv", 0)) / 1000
    adjusted = bool(offset or reserve)
    high = positive(d["voh_min_v"])
    low = nonnegative(d["vol_max_v"])
    require(high > low, "输出高电平下限应大于低电平上限")
    rows = []
    draw = [0, 0]
    for name, item in named(d["receivers"]):
        fields(item, "vih_min_v vil_max_v high_ua low_ua count")
        vih = positive(item["vih_min_v"])
        vil = nonnegative(item["vil_max_v"])
        require(vih > vil, "接收门限顺序错误")
        count = integer(item["count"], 1, 10**6)
        mh, ml = high - vih - offset - reserve, vil - low - offset - reserve
        rows.append(
            [
                name,
                count,
                float(mh),
                float(ml),
                "电平不足"
                if min(mh, ml) < 0
                else "裕量为零"
                if min(mh, ml) == 0
                else "有裕量",
            ]
        )
        draw[0] += count * nonnegative(item["high_ua"])
        draw[1] += count * nonnegative(item["low_ua"])
    drive = []
    capacity = []
    for label, current, limit in zip(
        ["高", "低"],
        draw,
        [nonnegative(d["source_ma"]), nonnegative(d["sink_ma"])],
        strict=True,
    ):
        left = limit - current / 1000
        drive.append(
            [
                label,
                float(current / 1000),
                float(limit),
                float(left),
                "驱动不足" if left < 0 else "未超出",
            ]
        )
        capacity.append(
            [
                label,
                None if not current else limit * 1000 // current,
                "负载为零，无法推定" if not current else "仅按直流电流估算",
            ]
        )
    return {
        "levels": table(
            (
                f"最坏地偏移与预留共扣除 {float((offset + reserve) * 1000):g} mV"
                if adjusted
                else "保证电平与接收门限之差"
            ),
            "接收端 数量 高裕量V 低裕量V 判定",
            rows,
        ),
        "drive": table(
            "同一输出的最坏静态负载电流合计", "电平 需求mA 上限mA 余量mA 状态", drive
        ),
        "fanout": table(
            "整组接收端的静态扇出，不含电容与边沿限制", "电平 可带整组数 条件", capacity
        ),
    }


def traces(d):
    fields(
        d,
        "segments current_a resistivity_ohm_mm2_m budget_mv",
        "fixed_mohm width_loss_pct thickness_loss_pct",
    )
    fixed = nonnegative(d.get("fixed_mohm", 0))
    factor = (1 - exact(num(d.get("width_loss_pct", 0), 0, 99)) / 100) * (
        1 - exact(num(d.get("thickness_loss_pct", 0), 0, 99)) / 100
    )
    rho = positive(d["resistivity_ohm_mm2_m"])
    current = nonnegative(d["current_a"])
    budget = positive(d["budget_mv"])
    rows = []
    total = 0
    for name, item in named(d["segments"]):
        fields(item, "length_mm width_mm thickness_um")
        length = positive(item["length_mm"])
        cross = positive(item["width_mm"]) * positive(item["thickness_um"]) / 1000
        cross *= factor
        resistance = rho * length / cross  # 数值为 mΩ
        total += resistance
        rows.append(
            [
                name,
                float(cross),
                float(resistance),
                float(current * resistance),
                float(current**2 * resistance),
            ]
        )
    if fixed:
        rows.append(
            [
                "固定串联电阻",
                None,
                float(fixed),
                float(fixed * current),
                float(fixed * current**2),
            ]
        )
    trace = total
    total += fixed
    drop = total * current
    remaining = budget - fixed * current
    multiplier = float(max(1, current * trace / remaining)) if remaining > 0 else None
    return {
        "segments": table(
            "最坏截面积，按给定工况"
            if factor != 1
            else "串联等截面段，电阻率按给定工况",
            "段名 截面积mm² 电阻mΩ 压降mV 损耗mW",
            rows,
        ),
        "budget": table(
            "只计声明的串联段，回流路径须显式列出",
            "总电阻mΩ 总压降mV 总损耗mW 预算余量mV 判定",
            [
                [
                    float(total),
                    float(drop),
                    float(drop * current),
                    float(budget - drop),
                    "固定压降耗尽预算"
                    if remaining <= 0
                    else "压降超限"
                    if drop > budget
                    else "未超出",
                ]
            ],
        ),
        "scale": table(
            "固定电阻不随线宽变化，空值表示仅加宽不可达"
            if fixed
            else "仅按压降反算，不判定安全载流能力",
            "电流上限A 等比例加宽倍数",
            [[float(budget / total), multiplier]],
        ),
    }


def reservoir(d):
    fields(d, "step_a duration_us allowed_mv capacitors", "max_parallel residual_mv")
    current = positive(d["step_a"])
    duration = positive(d["duration_us"])
    limit = positive(d["allowed_mv"]) - nonnegative(d.get("residual_mv", 0))
    require(limit > 0, "预留压降须小于允许跌落")
    size = d.get("max_parallel")
    if "max_parallel" in d:
        integer(size, 1, 10**6)
    counts = {}
    rows = []
    for name, item in named(d["capacitors"]):
        fields(item, "effective_uf esr_mohm count")
        qty = integer(item["count"], 1, 10**6)
        cap = positive(item["effective_uf"]) * qty
        esr = nonnegative(item["esr_mohm"]) / qty
        jump = current * esr
        slope = current * duration * 1000 / cap
        remain = limit - jump
        if size:
            ratio = (jump + slope) * qty / limit
            minimum = -(-ratio.numerator // ratio.denominator)
            counts[name] = [
                qty,
                minimum,
                max(0, minimum - qty),
                "超过并联上限"
                if minimum > size
                else "现有数量超限"
                if qty > size
                else "需增配"
                if minimum > qty
                else "未超出",
            ]
        rows.append((name, cap, esr, jump, slope, remain))
    return {
        "bank": table(
            "各行是独立候选，同型号理想并联",
            "方案 总有效μF 等效ESRmΩ"
            + (" 现有数 最少总数 需增加 判定" if size else ""),
            [[n, float(c), float(z), *counts.get(n, [])] for n, c, z, *_ in rows],
        ),
        "droop": table(
            f"扣除预留后可用 {float(limit):g} mV，忽略 ESL 和控制环响应"
            if "residual_mv" in d
            else "恒定电流缺口，忽略 ESL 和控制环响应",
            "方案 瞬降mV 放电跌落mV 合计mV 余量mV 状态",
            [
                [
                    n,
                    float(j),
                    float(s),
                    float(j + s),
                    float(r - s),
                    "瞬降耗尽预算" if r <= 0 else "跌落超限" if s > r else "未超出",
                ]
                for n, _, _, j, s, r in rows
            ],
        ),
        "hold": table(
            "固定等效 ESR 反算，空值表示单靠增加电容量不可达",
            "方案 可维持μs 所需总有效μF",
            [
                [
                    n,
                    float(max(0, r) * c / (current * 1000)),
                    float(current * duration * 1000 / r) if r > 0 else None,
                ]
                for n, c, _, _, _, r in rows
            ],
        ),
    }


def ladder(d):
    fields(
        d,
        "bits pullup_ohm tolerance_pct error_codes keys_ohm",
        "guard_codes contact_ohm",
    )
    levels = 1 << integer(d["bits"], 1, 24)
    rp = positive(d["pullup_ohm"])
    contact = nonnegative(d.get("contact_ohm", 0))
    guard = integer(d.get("guard_codes", 0), 0, levels - 1)
    tol = exact(num(d["tolerance_pct"], 0, 99)) / 100
    noise = integer(d["error_codes"], 0, levels - 1)
    bands = []
    idle = 0
    for key, value in named(d["keys_ohm"]):
        if value is None:
            idle += 1
            center = lo = hi = levels - 1
        else:
            r = nonnegative(value)

            def code(t, r=r, extra=0):
                return min(
                    levels - 1,
                    levels
                    * (r * (1 + t) + extra)
                    // (r * (1 + t) + extra + rp * (1 - t)),
                )

            center, lo, hi = code(0), code(-tol), code(tol, extra=contact)
        bands.append([key, center, max(0, lo - noise), min(levels - 1, hi + noise)])
    require(idle <= 1 and len(bands) > 1, "至少两种状态且最多一个开路状态")
    bands.sort(key=lambda v: (v[1], v[0]))
    gaps = []
    split = []
    for a, b in pairwise(bands):
        gap = b[2] - a[3] - 1
        gaps.append(
            [
                a[0],
                b[0],
                gap,
                "码窗重叠"
                if gap < 0
                else "保护码不足"
                if gap < guard
                else "无空码"
                if gap == 0
                else "可分",
            ]
        )
        split.append([a[0], b[0], (a[3] + b[2]) // 2 if gap >= guard else None])
    return {
        "bands": table(
            "同源参考，上拉加单键下拉，空阻值表示松开",
            "状态 标称码 最低码 最高码",
            bands,
        ),
        "gaps": table(
            f"接触电阻上限 {float(contact):g} Ω，最少空码 {guard}"
            if guard or contact
            else "已计入两侧电阻容差及读数误差",
            "低侧 高侧 间隔码 状态",
            gaps,
        ),
        "split": table(
            "逐对分界，任一码窗重叠时勿套用整表", "低侧 高侧 低侧最大判定码", split
        ),
    }


ELECTRIC = {
    "G19": ("逻辑电平与扇出", logic, "levels drive fanout"),
    "G20": ("走线直流压降", traces, "segments budget scale"),
    "G21": ("负载阶跃储能", reservoir, "bank droop hold"),
    "G22": ("ADC 电阻按键", ladder, "bands gaps split"),
}
