"""ADC 采样建立时间复核。"""

from engineering import fields, integer, num, outcome, pos


def check(data):
    import math

    fields(
        data, "resolution_bits source_ohm switch_ohm sample_pf clock_mhz sample_cycles"
    )
    bits = integer(data["resolution_bits"], 1, 32)
    tau_ns = (
        (num(data["source_ohm"]) + pos(data["switch_ohm"]))
        * pos(data["sample_pf"])
        / 1000
    )
    need = tau_ns * (bits + 1) * math.log(2)
    hz = pos(data["clock_mhz"])
    actual = pos(data["sample_cycles"]) * 1000 / hz
    return outcome(
        {
            "tau_ns": tau_ns,
            "required_ns": need,
            "available_ns": actual,
            "min_integer_cycles": math.ceil(need * hz / 1000),
            "residual_lsb": 2**bits * math.exp(-actual / tau_ns),
            "margin_ns": actual - need,
        },
        ["采样窗口不足半个 LSB 建立要求"] if actual < need else [],
    )
