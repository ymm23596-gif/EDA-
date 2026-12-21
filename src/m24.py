"""治具坐标标定与针距复核。"""

from engineering import fields, ident, num, outcome, pair, pos, require, seq


def check(data):
    import dft

    fields(
        data,
        "guide pcb_uuid finish_digest side mirror_x anchors tolerance_mm min_pitch_mm",
        "fit",
    )
    guide = data["guide"]
    require(
        isinstance(guide, dict)
        and guide.get("units") == "mm"
        and guide.get("data_kind") in ("project", "fixture"),
        "引导文件或单位不符",
    )
    require(
        guide.get("pcb_uuid") == ident(data["pcb_uuid"])
        and guide.get("finish_digest") == ident(data["finish_digest"]),
        "测试点版本不符",
    )
    seq(guide["points"])
    dft.validate(guide)
    side = data["side"]
    require(
        side in ("top", "bottom") and type(data["mirror_x"]) is bool,
        "请明确板面与镜像方式",
    )
    tolerance = num(data["tolerance_mm"])
    pitch = pos(data["min_pitch_mm"])

    def point(xy, mirror=False):
        x, y = pair(xy, -1e15)
        return complex(-x if mirror else x, y)

    anchors = []
    for row in seq(data["anchors"], 32):
        fields(row, "pcb fixture")
        anchors.append((point(row["pcb"], data["mirror_x"]), point(row["fixture"])))
    require(len(anchors) >= 3, "至少三个基准点")
    require(
        len({p for p, _ in anchors}) == len(anchors) == len({q for _, q in anchors}),
        "PCB 或治具出现重复基准",
    )
    method = data.get("fit", "two_point")
    require(method in ("two_point", "least_squares"), "未知拟合方式")
    a, b = anchors[0]
    c, d = anchors[1]
    require(abs(c - a) > 1e-9 and abs(d - b) > 1e-9, "标定基准重合")
    axis = (c - a) / abs(c - a)
    require(
        any(abs(((p - a) / axis).imag) > max(1e-9, tolerance) for p, _ in anchors[2:]),
        "缺少独立的非共线基准",
    )
    rot = (d - b) / abs(d - b) / axis
    if method == "least_squares":
        a = sum(p for p, _ in anchors) / len(anchors)
        b = sum(q for _, q in anchors) / len(anchors)
        covariance = sum((p - a).conjugate() * (q - b) for p, q in anchors)
        require(abs(covariance) > 1e-18, "标定方向退化")
        rot = covariance / abs(covariance)
    residuals = [abs((p - a) * rot + b - q) for p, q in anchors]
    residual = max(residuals)
    issues = ["标定残差超限"] if residual > tolerance + 1e-9 else []
    probes = []
    for i, row in enumerate(guide["points"], 1):
        if row["side"] == side:
            z = (point(row["xy"], data["mirror_x"]) - a) * rot + b
            probes.append((i, row["net"], z))
    require(probes, "该面没有可用接触点")
    closest = min(
        ((abs(z - y), i, j) for i, _, z in probes for j, _, y in probes if i < j),
        default=None,
    )
    if closest and closest[0] < pitch - 1e-9:
        issues.append(f"第 {closest[1]} 与 {closest[2]} 点针距不足")
    import math

    rows = [{"index": i, "net": net, "xy_mm": [z.real, z.imag]} for i, net, z in probes]
    return outcome(
        {
            "fit": method,
            "max_residual_mm": residual,
            "residuals_mm": residuals,
            "rms_mm": math.sqrt(math.fsum(x * x for x in residuals) / len(anchors)),
            "worst_anchor": residuals.index(residual) + 1,
            "closest_indices": list(closest[1:]) if closest else None,
            "pitch_margin_mm": closest[0] - pitch if closest else None,
            "min_pitch_mm": closest[0] if closest else None,
            "review_points": [] if issues else rows,
        },
        issues,
    )
