"""信号与参数设计组。所有结果为给定参数下的理想模型。"""

import math
import statistics
from itertools import combinations_with_replacement

from bench_tables import numbers, pairs, table
from engineering import exact, fields, integer, num, pos, require, seq


def resistors(d):
    fields(d, "values_ohm target_ohm tolerance_pct", "max_error_pct")
    values = sorted(set(numbers(d["values_ohm"], 1e-12, 1e12, 128)))
    target = pos(d["target_ohm"])
    tol = num(d["tolerance_pct"], 0, 99) / 100
    out = {}
    winners = []
    for name, label in [("series", "串联"), ("parallel", "并联")]:
        rows = []
        for a, b in combinations_with_replacement(values, 2):
            result = a + b if name == "series" else a * b / (a + b)
            rows.append(
                [
                    a,
                    b,
                    result,
                    100 * (result - target) / target,
                    result * (1 - tol),
                    result * (1 + tol),
                ]
            )
        rows.sort(key=lambda r: (abs(r[3]), r[0], r[1]))
        out[name] = table(
            label + "候选（前五，允许同值两只）",
            "R1/Ω R2/Ω 等效Ω 偏差% 最小Ω 最大Ω",
            rows[:5],
        )
        winners.append([label, *rows[0][:4]])
    out["best"] = table(
        "两种接法的最小标称偏差",
        "接法 R1/Ω R2/Ω 等效Ω 偏差%",
        sorted(winners, key=lambda r: abs(r[-1])),
    )
    if "max_error_pct" in d:
        limit = exact(num(d["max_error_pct"]))
        # 标称最优不一定是最坏偏差最优。按精确十进制重新比较全部组合。
        candidates = []
        t = exact(target)
        p = exact(d["tolerance_pct"]) / 100
        for a, b in combinations_with_replacement(values, 2):
            x, y = exact(a), exact(b)
            for label, value in [("串联", x + y), ("并联", x * y / (x + y))]:
                worst = (abs(value - t) + value * p) * 100 / t
                candidates.append((worst, label, a, b, value))
        out["best"] = table(
            "按两端容差的最大绝对偏差排序",
            "接法 R1/Ω R2/Ω 等效Ω 最坏偏差% 上限% 判定",
            [
                [
                    label,
                    a,
                    b,
                    float(v),
                    float(w),
                    float(limit),
                    "满足" if w <= limit else "超限",
                ]
                for w, label, a, b, v in sorted(candidates)[:5]
            ],
        )
    return out


def filters(d):
    fields(d, "r_ohm c_nf frequencies_hz", "tolerances_pct")
    tau = pos(d["r_ohm"]) * pos(d["c_nf"]) * 1e-9
    cutoff = 1 / (math.tau * tau)
    low = []
    high = []
    for hz in numbers(d["frequencies_hz"], 1e-12):
        ratio = hz / cutoff
        mag = math.hypot(1, ratio)
        low.append(
            [hz, 1 / mag, -20 * math.log10(mag), -math.degrees(math.atan(ratio))]
        )
        high.append(
            [
                hz,
                ratio / mag,
                20 * math.log10(ratio / mag),
                math.degrees(math.atan(1 / ratio)),
            ]
        )
    cols = "频率Hz 幅值比 增益dB 相位°"
    corner = table("理想无负载一阶 RC", "时间常数s 截止频率Hz", [[tau, cutoff]])
    if "tolerances_pct" in d:
        r, c = [num(v, 0, 99) / 100 for v in seq(d["tolerances_pct"], 2)]
        lo = cutoff / ((1 + r) * (1 + c))
        hi = cutoff / ((1 - r) * (1 - c))
        corner = table(
            "理想无负载一阶 RC，容差按独立端点组合",
            "时间常数s 标称Hz 最低Hz 最高Hz",
            [[tau, cutoff, lo, hi]],
        )
        cols += " 幅值下界 幅值上界"
        for a, b in zip(low, high):
            f = a[0]
            a.extend([lo / math.hypot(f, lo), hi / math.hypot(f, hi)])
            b.extend([f / math.hypot(f, hi), f / math.hypot(f, lo)])
    return {
        "corner": corner,
        "low": table("低通响应", cols, low),
        "high": table("高通响应", cols, high),
    }


def capture(d):
    fields(
        d,
        "channels rate_hz bytes_per_sample seconds buffer_bytes link_bytes_s",
        "overhead_bytes pause_ms",
    )
    frame = integer(d["channels"], 1, 1024) * integer(d["bytes_per_sample"], 1, 16)
    rate = integer(d["rate_hz"], 1, 10**9)
    seconds = integer(d["seconds"], 1, 86400)
    memory = integer(d["buffer_bytes"], 1, 10**15)
    bandwidth = integer(d["link_bytes_s"], 0, 10**15)
    frame += integer(d.get("overhead_bytes", 0), 0, 65535)
    demand = rate * frame
    deficit = max(0, demand - bandwidth)
    extra = []
    labels = ""
    if "pause_ms" in d or "overhead_bytes" in d:
        pause = integer(d.get("pause_ms", 0), 0, seconds * 1000)
        # 首帧在 0 时刻到达，前 pause 毫秒无输出，整帧入队后按恒速输出。
        n = rate * seconds

        def peak(i):
            drained = bandwidth * max(0, i * 1000 - rate * pause) // (rate * 1000)
            return (i + 1) * frame - drained

        cut = min(n - 1, rate * pause // 1000)
        required = max(frame, peak(cut), peak(min(n - 1, cut + 1)), peak(n - 1))
        labels = " 启动暂停ms 峰值需求B 峰值余量B"
        extra = [pause, required, memory - required]
    return {
        "stream": table(
            "含指定帧开销" if extra else "整帧持续采样，不含协议开销",
            "每帧B 每秒B 链路余量B每秒",
            [[frame, demand, bandwidth - demand]],
        ),
        "storage": table(
            "完整记录与纯内存采集",
            "总字节数 可存整帧 内存时长s",
            [[seconds * demand, memory // frame, (memory // frame) / rate]],
        ),
        "buffer": table(
            "恒速流出，按平均速率估算积压",
            "累积B 容量余量B 填满时间s" + labels,
            [
                [
                    seconds * deficit,
                    memory - seconds * deficit,
                    memory / deficit if deficit else None,
                    *extra,
                ]
            ],
        ),
    }


def adc(d):
    fields(d, "bits vref_v codes inputs_v", "lower_v")
    levels = 1 << integer(d["bits"], 1, 32)
    vref = pos(d["vref_v"])
    lower = num(d.get("lower_v", 0), -1e15)
    require(lower < vref, "下限必须低于参考上限")
    step = (exact(vref) - exact(lower)) / levels
    lsb = float(step)
    decoded = []
    for x in seq(d["codes"]):
        k = integer(x, 0, levels - 1)
        decoded.append([k, k * lsb, (k + 0.5) * lsb, (k + 1) * lsb])
    if lower:
        decoded = [
            [k, *[float(exact(lower) + step * i) for i in (k, exact(k + 0.5), k + 1)]]
            for k, *_ in decoded
        ]
    encoded = []
    for x in numbers(d["inputs_v"]):
        k = max(0, min(levels - 1, (exact(x) - exact(lower)) // step))
        encoded.append(
            [
                x,
                k,
                float(exact(lower) + step * exact(k + 0.5) - exact(x))
                if lower
                else (k + 0.5) * lsb - x,
                "超范围" if x < lower or x >= vref else "范围内",
            ]
        )
    return {
        "scale": table(
            "偏移二进制，左闭右开" if lower else "理想单极性 ADC，左闭右开",
            "量化级数 每步V",
            [[levels, lsb]],
        ),
        "decode": table("码值对应电压区间", "码值 下界V 中心V 上界V", decoded),
        "encode": table("输入编码与中心误差", "输入V 码值 误差V 状态", encoded),
    }


def calibration(d):
    fields(d, "samples predict", "max_residual")
    xy = pairs(d["samples"])
    x, y = zip(*xy)
    require(max(x) > min(x) and max(x) - min(x) >= 1e-12, "标定输入跨度不足")
    a, b = statistics.linear_regression(x, y)
    residuals = [[i, j, a * i + b, j - (a * i + b)] for i, j in xy]
    rms = math.sqrt(math.fsum(t[3] ** 2 for t in residuals) / len(xy))
    lo, hi = min(x), max(x)
    label = ""
    if "max_residual" in d:
        bound = num(d["max_residual"])
        label = " 限值 判定"
        for row in residuals:
            row.extend([bound, "超限" if abs(row[-1]) > bound else "满足"])
    return {
        "fit": table("最小二乘标定 y = ax + b", "斜率a 截距b 残差RMS", [[a, b, rms]]),
        "residual": table("逐点残差", "输入 参考 拟合 参考减拟合" + label, residuals),
        "predict": table(
            "标定换算",
            "输入 预测 范围",
            [
                [v, a * v + b, "内插" if lo <= v <= hi else "外推"]
                for v in numbers(d["predict"])
            ],
        ),
    }


SIGNAL = {
    "G04": ("双电阻选配", resistors, "series parallel best"),
    "G05": ("RC 频响", filters, "corner low high"),
    "G06": ("连续采集预算", capture, "stream storage buffer"),
    "G07": ("ADC 码值换算", adc, "scale decode encode"),
    "G08": ("线性标定", calibration, "fit residual predict"),
}
