"""ADC 采样建立时间与硬件档位复核。"""

import math

from engineering import fields, integer, num, outcome, pos, require, seq


def check(data):
    fields(
        data,
        "resolution_bits source_ohm switch_ohm sample_pf clock_mhz sample_cycles",
        "cycle_options",
    )
    bits = integer(data["resolution_bits"], 1, 32)
    switch = pos(data["switch_ohm"])
    capacitance = pos(data["sample_pf"])
    tau_ns = (num(data["source_ohm"]) + switch) * capacitance / 1000
    factor = (bits + 1) * math.log(2)
    need = tau_ns * factor
    mhz = pos(data["clock_mhz"])
    cycles = pos(data["sample_cycles"])
    actual = cycles * 1000 / mhz
    issues = []
    if actual < need:
        issues.append("采样窗口不足半个 LSB 建立要求")
    feasible = []
    if "cycle_options" in data:
        choices = [pos(t) for t in seq(data["cycle_options"], 128)]
        require(len(set(choices)) == len(choices), "采样档位重复")
        if cycles not in choices:
            issues.append("当前采样周期不在硬件档位表")
        feasible = sorted(t for t in choices if t * 1000 / mhz >= need)
        if not feasible:
            issues.append("所有采样档位均不足")
    limit = actual * 1000 / (capacitance * factor) - switch
    return outcome(
        {
            "tau_ns": tau_ns,
            "required_ns": need,
            "available_ns": actual,
            "min_integer_cycles": math.ceil(need * mhz / 1000),
            "residual_lsb": 2**bits * math.exp(-actual / tau_ns),
            "margin_ns": actual - need,
            "max_source_ohm": limit if limit >= 0 else None,
            "max_clock_mhz": cycles * 1000 / need,
            "first_feasible_cycles": feasible[0] if feasible else None,
        },
        issues,
    )
