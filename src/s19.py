"""周期能耗、峰值与续航预算。"""

from engineering import exact, fields, ident, num, outcome, pos, require, seq


def check(data):
    fields(
        data,
        "energy_wh usable_pct always_on_mw target_h period_ms states",
        "input_limit_mw",
    )
    usable = exact(num(data["usable_pct"], 1e-12, 100)) / 100
    available = exact(pos(data["energy_wh"])) * usable
    period = exact(pos(data["period_ms"]))
    target = exact(pos(data["target_h"]))
    constant = exact(num(data["always_on_mw"]))
    total_ms = 0
    energy = {}
    power = {}
    for row in seq(data["states"]):
        fields(row, "name duration_ms load_mw efficiency_pct")
        name = ident(row["name"])
        require(name not in energy, "重复工况")
        ms = exact(pos(row["duration_ms"]))
        total_ms += ms
        load = (
            exact(num(row["load_mw"]))
            * 100
            / exact(num(row["efficiency_pct"], 1e-12, 100))
        )
        energy[name] = ms * load
        power[name] = load + constant
    require(total_ms == period, "工况时长未覆盖一个完整周期")
    total = sum(energy.values()) + constant * period
    require(total > 0, "总消耗为零，不能估算续航")
    avg = total / period
    hours = available * 1000 / avg
    margin = hours - target
    issues = ["预计续航低于目标"] if margin < 0 else []
    peak = max(power.values())
    if "input_limit_mw" in data:
        cap = exact(pos(data["input_limit_mw"]))
        issues.extend(
            name + " 输入功率超限" for name, value in power.items() if value > cap
        )
    return outcome(
        {
            "average_input_mw": float(avg),
            "available_wh": float(available),
            "runtime_h": float(hours),
            "margin_h": float(margin),
            "share_pct": {k: float(v / total * 100) for k, v in energy.items()},
            "always_on_pct": float(constant * period / total * 100),
            "peak_input_mw": float(peak),
            "peak_states": [k for k, v in power.items() if v == peak],
            "required_energy_wh": float(avg * target / 1000 / usable),
            "daily_wh": float(avg * 24 / 1000),
        },
        issues,
    )
