"""同一计算器重算两份输入。仅比较声明的数据，不按缺项推定问题解除。"""

METRICS = {
    "M27": ("changed_count",),
    "M28": ("traceable_pct", "affected_count"),
    "S21": ("min_margin_v", "total_loss_mw"),
    "S22": ("dropout_margin_v", "thermal_margin_c"),
    "S23": ("power_margin_mw",),
    "S24": ("margin_us",),
    "S25": ("min_margin_ns",),
    "S26": ("equivalent_ohm",),
    "S27": ("actual_hz", "actual_duty_pct"),
    "S28": ("min_margin_mm",),
    "M19": ("logic_checked",),
    "M24": ("max_residual_mm", "min_pitch_mm", "pitch_margin_mm"),
    "M25": ("tested_pct", "first_pass_pct", "final_pass_pct"),
    "M26": ("executed_pct", "covered_pct"),
    "S15": ("rise_margin_ns", "sink_margin_ma"),
    "S16": ("evaluated_margin_pct",),
    "S17": ("margin_ns", "residual_lsb"),
    "S18": ("margin_v",),
    "S19": ("runtime_h", "peak_input_mw"),
}


def links(checks):
    coverage = checks.get("M26", {})
    reqs = coverage.get("requirements", {})
    return {k: set(reqs.get(k, [])) for k in coverage.get("project_ids", reqs)}


def compare(previous, current, old, new):
    rows = {}
    omissions = []
    for code in sorted(old.keys() | new.keys()):
        left = previous["results"].get(code)
        right = current["results"].get(code)
        if right is None:
            omissions.append(code + " 本版未执行")
        changes = {}
        if left and right:
            for key in METRICS.get(code, ()):
                a = left["values"].get(key)
                b = right["values"].get(key)
                if a is not None and b is not None:
                    changes[key] = {"before": a, "after": b, "delta": b - a}
        a, b = old.get(code, {}), new.get(code, {})
        rows[code] = {
            "before": left["ok"] if left else None,
            "after": right["ok"] if right else None,
            "fields": sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k)),
            "metrics": changes,
        }
    prior, now = links(old), links(new)
    for req in sorted(prior):
        if req not in now:
            omissions.append(req + " 未保留需求")
        elif prior[req] - now[req]:
            omissions.append(
                req + " 缺少检查 " + ",".join(sorted(prior[req] - now[req]))
            )
    if "project_ids" in old.get("M26", {}) and "project_ids" not in new.get("M26", {}):
        omissions.append("缺少项目级需求基线")
    return {
        "revision": previous["revision"],
        "input_sha256": previous["input_sha256"],
        "checks": rows,
        "omissions": omissions,
    }
