"""S10 按手册摘录的工作点计算。不得用超出曲线范围的外推值放行。"""
from graphlib import TopologicalSorter, CycleError
from math import isfinite


def num(value, *, signed=False, positive=False):
    if type(value) not in (int, float) or not isfinite(value) or (
        positive and value <= 0 or not signed and value < 0
    ):
        raise ValueError("数值不在有效范围")
    return value


def flag(value):
    if type(value) is not bool:
        raise ValueError("须明确给出布尔值")
    return value


def label(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("缺少名称或依据")
    return value


def point(curve, key):
    values = [num(v, positive=True) for x, v in curve if num(x, signed=True) == key]
    if len(values) != 1:
        raise ValueError(f"缺少唯一的手册曲线点 {key:g}")
    return values[0]


def single(kind, r, issue):
    def n(key):
        return num(r[key])

    def p(key):
        return num(r[key], positive=True)

    def defect(symptom, patch):
        issue("缺陷", symptom, patch)

    if kind == "io":
        hi, lo, peak = n("voh_min"), n("vol_max"), n("peak_v")
        ih, il, limit = n("vih_min"), n("vil_max"), n("input_max")
        if not lo < hi <= peak or not il < ih <= limit:
            raise ValueError("输出或输入电压界限矛盾")
        if hi < ih or lo > il or peak > limit:
            defect(f"直连高低电平 {hi:g}/{lo:g} V，峰值 {peak:g} V 与接收端不兼容",
                   f"加入电平转换或更换驱动，保证 VOH≥{ih:g} V、VOL≤{il:g} V、峰值≤{limit:g} V")
        if flag(r["high_z"]) and r["bias"] == "none":
            defect("高阻期间输入悬浮", f"按默认电平配置 {p('bias_ohm'):g} Ω {label(r['default_pull'])}并复核漏电流")
        elif r["bias"] not in ("up", "down", "keeper", "none"):
            raise ValueError("上下拉状态未知")
        return {"high_margin_v": hi-ih, "low_margin_v": il-lo, "peak_margin_v": limit-peak}

    if kind == "i2c":
        v, low, sink = p("vdd_v"), n("vol_v"), p("iol_ma")
        if v <= low:
            raise ValueError("上拉电压与低电平矛盾")
        lower = (v-low)*1000/sink
        upper = p("rise_ns")*1000/(0.8473*p("bus_pf"))
        resistors = r["pullups_ohm"]
        if not isinstance(resistors, list):
            raise ValueError("上拉电阻须列出全部并联支路")
        actual = 1/sum(1/num(x, positive=True) for x in resistors) if resistors else None
        if lower > upper:
            defect(f"上拉窗口无解，最小 {lower:.2f} Ω 超过最大 {upper:.2f} Ω",
                   f"分段减小总线电容至小于 {p('rise_ns')*1000/(0.8473*lower):.2f} pF 或放宽上升时间后重算")
        elif actual is None or not lower <= actual <= upper:
            defect(f"并联上拉 {actual if actual else '缺失'} Ω，超出允许窗口",
                   f"调整支路，使等效阻值位于 {lower:.2f}～{upper:.2f} Ω，计入阻值偏差")
        stretch = n("stretch_us")
        if stretch > n("master_timeout_us"):
            defect(f"从机拉伸 {stretch:g} µs 超过主机容限", f"启用时钟拉伸并设置超时至少 {stretch:g} µs，或更换兼容主机")
        return {"min_ohm": lower, "max_ohm": upper, "effective_ohm": actual}

    if kind in ("spi", "can"):
        target, tolerance = p("z0_ohm"), n("tolerance_ohm")
        if tolerance >= target:
            raise ValueError("端接公差无效")
        if kind == "spi":
            driver = n("driver_ohm")
            actual = driver + n("series_ohm")
            if abs(actual-target) > tolerance:
                fix = (f"源端串阻调整为约 {target-driver:g} Ω" if driver <= target
                       else f"更换输出阻抗不高于 {target:g} Ω 的驱动并重算串阻")
                issue("风险", f"源端合计 {actual:g} Ω 与 {target:g} Ω 走线不匹配", fix+"，复核边沿与反射")
            return {"source_ohm": actual}
        ends = r["terminations_ohm"]
        if not isinstance(ends, dict):
            raise ValueError("需按端点列出端接")
        if set(ends) != {"left", "right"} or any(abs(num(x, positive=True)-target) > tolerance for x in ends.values()):
            defect(f"线型总线端接 {ends} 与线缆不符", f"仅在两物理末端各放 {target:g}±{tolerance:g} Ω 等效端接")
        return {"ends": ends}

    if kind == "irq":
        modes = {"rising", "falling", "high", "low"}
        mode = r["signal"]
        if mode not in modes or r["configured"] not in modes:
            raise ValueError("中断触发类型未知")
        if mode != r["configured"]:
            defect(f"输出要求 {mode}，接收端配置 {r['configured']}", f"将接收端触发改为 {mode} 并复核清中断时序")
        if flag(r["shared"]) and not flag(r["all_open_drain"]):
            defect("共享中断存在推挽冲突", "分配独立输入或全部改为开漏并核对外部上拉")
        return {"trigger": mode}

    if kind == "bias":
        factor = point(r["curve_v_factor"], n("bias_v"))
        effective = p("nominal_uf")*factor
        required = p("min_uf")
        if effective < required:
            defect(f"偏压下有效容量 {effective:g} µF 小于 {required:g} µF",
                   f"按相同系数需标称至少 {required/factor:.4g} µF，换型后按新曲线复算")
        return {"effective_uf": effective, "margin_uf": effective-required}

    if kind == "soa":
        if not isinstance(r["points"], list) or not r["points"]:
            raise ValueError("缺少开关工作点")
        checks = []
        for index, op in enumerate(r["points"], 1):
            try:
                v, duration, current = [num(op[k], positive=True) for k in ("vds_v", "pulse_us", "id_a")]
                temp = num(op["case_c"], signed=True)
                mode = label(op["mode"])
                windows = [c for c in r["curves"] if num(c["pulse_us"], positive=True) == duration
                           and c["mode"] == mode]
                if len(windows) != 1:
                    raise ValueError("缺少对应脉宽和重复条件的唯一 SOA 曲线")
                curve = windows[0]
                factor = point(curve["case_c_factor"], temp)
                if factor > 1:
                    raise ValueError("温度降额系数大于 1")
                limit = point(curve["vds_id"], v)*factor
                if current > limit:
                    defect(f"点 {index}，{mode}，{v:g} V、{duration:g} µs、{temp:g} ℃ 下 {current:g} A 超界",
                           f"该点限流至低于 {limit:g} A，或选同条件降额后 SOA 大于 {current:g} A 的器件")
                checks.append({"point": index, "limit_a": limit, "margin_a": limit-current})
            except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
                issue("缺失", f"点 {index} 未核实，{exc}", "补齐同电压、脉宽、重复条件的 SOA 与对应温度降额曲线")
        return {"points": checks}

    if kind == "thermal":
        ambient = num(r["ambient_c"], signed=True)
        max_t = num(r["tj_max_c"], signed=True)
        delta = n("loss_w")*p("theta_ja")
        margin = max_t-ambient-delta
        reserve = n("reserve_c")
        if not flag(r["board_matched"]):
            issue("缺失", "热阻与实际板级边界未核实", "补同铺铜、安装和风速条件的有效热阻或实测温升")
        if margin < reserve or margin <= 0:
            budget = (max_t-ambient-reserve)/p("theta_ja")
            fix = (f"将损耗降至 {budget:.4g} W 以下或降低热阻" if budget > 0
                   else f"降环境温度至 {max_t-reserve-delta:g} ℃ 以下或提高器件结温等级")
            issue("缺陷" if margin <= 0 else "风险", f"估算结温 {ambient+delta:g} ℃，剩余 {margin:g} ℃，要求 {reserve:g} ℃", fix)
        return {"rise_c": delta, "junction_c": ambient+delta, "margin_c": margin}

    raise ValueError("未知审查项")


def timing(rows, times, nets, issue):
    """求解差分约束 min <= t[b]-t[a] <= max，并单独检查零延迟的使能环。"""
    results = {}
    for phase in ("on", "off"):
        graph = TopologicalSorter()
        edges = []
        for index, row in rows:
            if row["phase"] != phase:
                continue
            a, b = row["from"], row["to"]
            if a not in nets or b not in nets or a == b:
                issue(index, "缺失", "电源轨未对应 M04 网表", "补齐源轨、目标轨与 PGOOD/EN 关系")
                continue
            lower, upper = num(row["min_ms"], signed=True), num(row["max_ms"], signed=True)
            if flag(row["requires_good"]):
                graph.add(b, a)
                lower = max(0, lower)
            edges.extend([(a, b, upper, index), (b, a, -lower, index)])
            try:
                gap = num(times[phase][b])-num(times[phase][a])
                if not lower <= gap <= upper:
                    issue(index, "缺陷", f"{phase} {a}→{b} 间隔 {gap:g} ms 越限",
                          f"修改 EN 延迟或放电路径，使间隔处于 {lower:g}～{upper:g} ms 并重解全板时序")
            except (KeyError, ValueError, TypeError, ArithmeticError):
                issue(index, "缺失", f"缺少 {phase} {a}→{b} 事件时间", "补充同一基准下的两轨事件时间，单位 ms")
        if not edges:
            continue
        try:
            tuple(graph.static_order())
        except CycleError as exc:
            cycle = exc.args[1]
            for i, r in rows:
                if r["phase"] == phase and r["requires_good"] and (r["from"], r["to"]) in zip(cycle, cycle[1:]):
                    issue(i, "缺陷", "使能依赖死锁 " + " → ".join(cycle),
                          f"解除 {r['to']} 对环内 {r['from']} 的硬依赖，改用独立时序源并复算延迟窗口")
        # 加一条零权超级源到每个节点，负环代表各芯片的手册窗口无法同时满足。
        dist = {v: 0 for a, b, _, _ in edges for v in (a, b)}
        pred = {}
        for _ in dist:
            changed = None
            for a, b, weight, i in edges:
                if dist[b] > dist[a]+weight+1e-10:
                    dist[b] = dist[a]+weight
                    pred[b] = a, i
                    changed = b
            if changed is None:
                break
        if changed is not None:
            for _ in dist:
                changed = pred[changed][0]
            seen = set()
            while changed not in seen:
                seen.add(changed)
                changed, i = pred[changed]
                row = dict(rows)[i]
                issue(i, "缺陷", f"{phase} 跨手册时序窗口无联合解",
                      f"核对 {row['from']}→{row['to']} 的 {row['min_ms']:g}～{row['max_ms']:g} ms 窗口，"
                      "更换不兼容的时序器或调整依赖后重算")
        else:
            results[phase] = {v: t-min(dist.values()) for v, t in dist.items()}
    return results
