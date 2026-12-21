"""信号与参数设计组。所有结果为给定参数下的理想模型。"""

import math
import statistics
from itertools import combinations_with_replacement

from bench_tables import numbers, pairs, table
from engineering import exact, fields, integer, num, pos, require, seq


def resistors(d):
    fields(d, "values_ohm target_ohm tolerance_pct")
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
    return out


def filters(d):
    fields(d, "r_ohm c_nf frequencies_hz")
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
    return {
        "corner": table("理想无负载一阶 RC", "时间常数s 截止频率Hz", [[tau, cutoff]]),
        "low": table("低通响应", cols, low),
        "high": table("高通响应", cols, high),
    }


def capture(d):
    fields(d, "channels rate_hz bytes_per_sample seconds buffer_bytes link_bytes_s")
    frame = integer(d["channels"], 1, 1024) * integer(d["bytes_per_sample"], 1, 16)
    rate = integer(d["rate_hz"], 1, 10**9)
    seconds = integer(d["seconds"], 1, 86400)
    memory = integer(d["buffer_bytes"], 1, 10**15)
    bandwidth = integer(d["link_bytes_s"], 0, 10**15)
    demand = rate * frame
    deficit = max(0, demand - bandwidth)
    return {
        "stream": table(
            "整帧持续采样，不含协议开销",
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
            "累积B 容量余量B 填满时间s",
            [
                [
                    seconds * deficit,
                    memory - seconds * deficit,
                    memory / deficit if deficit else None,
                ]
            ],
        ),
    }


def adc(d):
    fields(d, "bits vref_v codes inputs_v")
    levels = 1 << integer(d["bits"], 1, 32)
    vref = pos(d["vref_v"])
    lsb = vref / levels
    decoded = []
    for x in seq(d["codes"]):
        k = integer(x, 0, levels - 1)
        decoded.append([k, k * lsb, (k + 0.5) * lsb, (k + 1) * lsb])
    encoded = []
    for x in numbers(d["inputs_v"]):
        k = max(0, min(levels - 1, exact(x) * levels // exact(vref)))
        encoded.append(
            [x, k, (k + 0.5) * lsb - x, "超范围" if x < 0 or x >= vref else "范围内"]
        )
    return {
        "scale": table("理想单极性 ADC，左闭右开", "量化级数 每步V", [[levels, lsb]]),
        "decode": table("码值对应电压区间", "码值 下界V 中心V 上界V", decoded),
        "encode": table("输入编码与中心误差", "输入V 码值 误差V 状态", encoded),
    }


def calibration(d):
    fields(d, "samples predict")
    xy = pairs(d["samples"])
    x, y = zip(*xy)
    require(max(x) > min(x) and max(x) - min(x) >= 1e-12, "标定输入跨度不足")
    a, b = statistics.linear_regression(x, y)
    residuals = [[i, j, a * i + b, j - (a * i + b)] for i, j in xy]
    rms = math.sqrt(math.fsum(t[3] ** 2 for t in residuals) / len(xy))
    lo, hi = min(x), max(x)
    return {
        "fit": table("最小二乘标定 y = ax + b", "斜率a 截距b 残差RMS", [[a, b, rms]]),
        "residual": table("逐点残差", "输入 参考 拟合 参考减拟合", residuals),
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
