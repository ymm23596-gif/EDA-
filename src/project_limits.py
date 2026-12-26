"""用本次计算的原始结果核对项目自定限值。数值不取自用户的通过标记。"""

from engineering import exact, fields, num, require

# 每项只暴露有明确含义的数字。嵌套结果先按最不利值汇总。
METRICS = {
    "M19": "connections_count logic_checked minimum_logic_v",
    "M20": "assigned_count reserved_count conflicts_count",
    "M21": "min_margin_ms latest_ms blocked_count",
    "M22": "min_margin_mm chains_count",
    "M23": "fitted_count dnp_count smt_count",
    "M24": "max_residual_mm rms_mm min_pitch_mm pitch_margin_mm",
    "M25": "tested_pct first_pass_pct final_pass_pct recovered_count remaining_count",
    "M26": "covered_pct executed_pct missing_checks_count unlinked_checks_count",
    "M27": "changed_count nc_changes_count added_count removed_count protected_changes_count",
    "M28": "traceable_pct affected_count incomplete_count",
    "S15": "rise_ns rise_margin_ns sink_margin_ma max_bus_pf",
    "S16": "worst_pct margin_pct evaluated_margin_pct",
    "S17": "margin_ns residual_lsb required_ns max_clock_mhz",
    "S18": "margin_v max_input_ma min_input_ma",
    "S19": "runtime_h margin_h average_input_mw peak_input_mw required_energy_wh",
    "S20": "selected_margin_pf feasible_ids_count",
    "S21": "min_margin_v total_ma total_loss_mw shared_drop_v",
    "S22": "junction_c dropout_margin_v thermal_margin_c loss_mw",
    "S23": "power_margin_mw peak_mw minimum_ma maximum_ma",
    "S24": "margin_us first_us last_us",
    "S25": "min_margin_ns max_clock_mhz setup_margin_ns hold_margin_ns",
    "S26": "equivalent_ohm endpoints_count",
    "S27": "step_pct actual_hz actual_duty_pct",
    "S28": "min_margin_mm clearance_mm ring_mm",
}


def metrics(code, v):
    names = METRICS[code].split()
    out = {k: v.get(k) for k in names}
    for k in names:
        source = v.get(k.removesuffix("_count"))
        if k.endswith("_count") and isinstance(source, (list, dict)):
            out[k] = len(source)
    if code == "M19":
        out["minimum_logic_v"] = min(
            (min(x["low_v"], x["high_v"]) for x in v["logic_margins"]), default=None
        )
    if code == "M20":
        out["assigned_count"] = sum(pin is not None for pin in v["mapping"].values())
    if code == "S20":
        out["selected_margin_pf"] = next(
            (r["margin_pf"] for r in v["ranking"] if r["id"] == v["selected"]), None
        )
    if code == "S23":
        out["minimum_ma"], out["maximum_ma"] = v["current_ma"]
    groups = {
        "M21": ("timing", "margin_ms latest_ms"),
        "M22": ("chains", "margin_mm"),
        "S25": ("paths", "setup_margin_ns hold_margin_ns"),
        "S28": ("pins", "clearance_mm ring_mm"),
    }
    if code in groups:
        parent, keys = groups[code]
        for k in keys.split():
            rows = [x.get(k) for x in v[parent].values()]
            key = "min_" + k if k in ("margin_ms", "margin_mm") else k
            if rows and all(type(n) in (int, float) for n in rows):
                out[key] = max(rows) if k == "latest_ms" else min(rows)
    return out


def apply(code, row, limits):
    require(isinstance(limits, dict) and limits, "项目限值不能为空")
    values = metrics(code, row["values"])
    checks = {}
    for key, rule in limits.items():
        require(key in values, code + " 不支持此指标 " + key)
        fields(rule, "", "min max")
        require(rule, "必须给出 min 或 max")
        bounds = {k: exact(num(v, -1e15, 1e15)) for k, v in rule.items()}
        if len(bounds) == 2:
            require(bounds["min"] <= bounds["max"], key + " 限值上下界颠倒")
        x = values[key]
        if type(x) not in (float, int):
            margin = None
        else:
            margin = min(
                exact(x) - v if k == "min" else v - exact(x) for k, v in bounds.items()
            )
        ok = margin is not None and margin >= 0
        checks[key] = {
            "value": x,
            **rule,
            "margin": float(margin) if margin is not None else None,
            "ok": ok,
        }
        if not ok:
            row["issues"].append(
                key + (" 缺少计算依据" if margin is None else " 超出项目限值")
            )
    row["limits"] = checks
    row["ok"] = row["ok"] and not row["issues"]


def relaxations(before, after):
    lost = []
    for code, metrics in before.items():
        for key, rule in metrics.items():
            current = after.get(code, {}).get(key, {})
            for side, value in rule.items():
                if side not in current or (
                    current[side] < value if side == "min" else current[side] > value
                ):
                    lost.append(f"{code}.{key} 的 {side} 已移除或放宽")
    return lost


def schema():
    bound = {
        "type": "object",
        "minProperties": 1,
        "additionalProperties": False,
        "properties": {
            s: {"type": "number", "minimum": -1e15, "maximum": 1e15}
            for s in ("min", "max")
        },
    }
    return {
        "type": "object",
        "minProperties": 1,
        "additionalProperties": False,
        "properties": {
            code: {
                "type": "object",
                "minProperties": 1,
                "additionalProperties": False,
                "properties": {key: bound for key in names.split()},
            }
            for code, names in METRICS.items()
        },
    }
