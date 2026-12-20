"""从 M04 网表提取指定电阻网络，按已知电压边界做直流节点分析。"""

import itertools
import math
import re

from m10 import digest


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("工况必须是有限数值")
    return value


def solve_nodes(edges, fixed):
    keys = sorted({k for a, b, _ in edges for k in (a, b)} - set(fixed))
    n = len(keys)
    if n > 128:
        raise ValueError("直流子电路超过 128 个未知节点，需分区建模")
    idx = {k: i for i, k in enumerate(keys)}
    mat = [[0.0] * (n + 1) for _ in keys]
    for a, b, ohm in edges:
        for p, q in ((a, b), (b, a)):
            if p in fixed:
                continue
            row = mat[idx[p]]
            row[idx[p]] += 1 / ohm
            if q in fixed:
                row[-1] += fixed[q] / ohm
            else:
                row[idx[q]] -= 1 / ohm
    for i in range(n):
        pivot = max(range(i, n), key=lambda j: abs(mat[j][i]))
        mat[pivot], mat[i] = mat[i], mat[pivot]
        scale = mat[i][i]
        if abs(scale) < 1e-15:
            raise ValueError("存在浮空节点或数值病态，检查电压边界")
        mat[i] = [x / scale for x in mat[i]]
        for j in range(n):
            if i != j:
                factor = mat[j][i]
                mat[j] = [x - factor * y for x, y in zip(mat[j], mat[i], strict=True)]
    return fixed | {k: number(mat[i][-1]) for i, k in enumerate(keys)}


def solve(state, plan):
    sch = state["schematic"]
    if (
        not sch.get("fingerprint")
        or sch["fingerprint"] != plan["fingerprint"]
        or sch["data_kind"] != plan["data_kind"]
    ):
        raise ValueError("直流工况与工程版本不符")
    handoff = sch["handoff"]
    pins = handoff["pin_nets"]
    fixed = {k: number(v) for k, v in plan["fixed_v"].items()}
    nodes = set()
    specs = {}
    varying = []
    for ref, spec in plan["resistors"].items():
        if not re.fullmatch(r"R[0-9]+", ref) or len(pins[ref]) != 2:
            raise ValueError("仅接受 M04 中的双脚电阻位号")
        a, b = pins[ref].values()
        if not a or not b or a == b or {a, b} - set(handoff["networks"]):
            raise ValueError(ref + " 两端网络无效")
        nodes.update([a, b])
        r = number(spec["ohm"])
        tol = number(spec.get("tol", 0))
        mw = number(spec["max_mw"])
        if r <= 0 or mw <= 0 or not 0 <= tol < 1:
            raise ValueError(ref + " 阻值、功耗限额或容差异常")
        specs[ref] = (a, b, r, tol, mw)
        if tol:
            varying.append(ref)
    if (
        not fixed
        or not set(fixed) <= nodes
        or not plan["limits_v"]
        or not set(plan["limits_v"]) <= nodes - set(fixed)
    ):
        raise ValueError("须指定子电路内的电压边界和未知节点验收范围")
    if len(varying) > 10:
        raise ValueError("容差扫描最多支持 10 颗带容差的电阻")
    external = sorted(
        ref
        for ref, row in pins.items()
        if ref not in specs and set(row.values()) & (nodes - set(fixed))
    )
    if external and not str(plan.get("open_load_basis") or "").strip():
        raise ValueError("需说明未建模负载的开路依据 " + str(external))
    if any(ref not in specs and re.fullmatch(r"R[0-9]+", ref) for ref in external):
        raise ValueError("内部节点存在漏建的电阻")
    cases = [{}]
    if varying:
        cases.extend(
            dict(zip(varying, v, strict=True))
            for v in itertools.product((-1, 1), repeat=len(varying))
        )
    samples = []
    for corner in cases:
        edges = [
            (a, b, r * (1 + corner.get(ref, 0) * tol))
            for ref, (a, b, r, tol, _) in specs.items()
        ]
        v = solve_nodes(edges, fixed)
        p = {
            ref: number(1000 * (v[a] - v[b]) ** 2 / r)
            for ref, (a, b, r) in zip(specs, edges, strict=True)
        }
        samples.append((v, p))
    issues = []
    spans = {}
    for k, (lo, hi) in plan["limits_v"].items():
        if number(lo) > number(hi):
            raise ValueError(k + " 电压上下限反向")
        values = [v[k] for v, _ in samples]
        spans[k] = [min(values), max(values)]
        if min(values) < lo or max(values) > hi:
            issues.append(f"{k} 电压超出 {lo}–{hi} V")
    peak = {ref: max(p[ref] for _, p in samples) for ref in specs}
    issues.extend(
        f"{ref} 功耗超出 {specs[ref][-1]} mW"
        for ref, val in peak.items()
        if val > specs[ref][-1]
    )
    return {
        "status": "发现问题" if issues else "所列直流工况通过",
        "evidence": "节点电压法解析估算，仅含指定电阻、理想电压源与容差角点",
        "issues": issues,
        "external_open": external,
        "basis": plan.get("open_load_basis"),
        "cases": len(samples),
        "nominal_v": samples[0][0],
        "range_v": spans,
        "peak_mw": peak,
        "plan_id": digest(plan),
    }
