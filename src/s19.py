"""占空比能耗与续航预算。"""

from engineering import fields, ident, num, outcome, pos, require, seq


def check(data):
    import math

    fields(data, "energy_wh usable_pct always_on_mw target_h period_ms states")
    available = pos(data["energy_wh"]) * num(data["usable_pct"], 1e-12, 100) / 100
    period = pos(data["period_ms"])
    total_ms = 0
    energy = {}
    for row in seq(data["states"]):
        fields(row, "name duration_ms load_mw efficiency_pct")
        name = ident(row["name"])
        require(name not in energy, "重复工况")
        ms = pos(row["duration_ms"])
        total_ms += ms
        energy[name] = (
            ms * num(row["load_mw"]) * 100 / num(row["efficiency_pct"], 1e-12, 100)
        )
    require(math.isclose(total_ms, period, rel_tol=1e-9), "工况时长未覆盖一个完整周期")
    active = sum(energy.values())
    total = active + num(data["always_on_mw"]) * period
    require(total > 0, "总消耗为零，不能估算续航")
    avg = total / period
    hours = available * 1000 / avg
    margin = hours - pos(data["target_h"])
    return outcome(
        {
            "average_input_mw": avg,
            "available_wh": available,
            "runtime_h": hours,
            "margin_h": margin,
            "share_pct": {k: v / total * 100 for k, v in energy.items()},
            "always_on_pct": (total - active) / total * 100,
        },
        ["预计续航低于目标"] if margin < 0 else [],
    )
