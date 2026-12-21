"""M08 → M11 可选 ICT 参考坐标。没有治具坐标变换，也不生成加工数据。"""

import csv
import io
import json
import math

LABEL = "ICT 测试点与弹簧针参考（需 M08 核对）"
FILES = ("TestPoints.csv", "ProbeGuide.json")


def label(value):
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def prepare(source, record):
    """仅在 M08 收到坐标基准后调用，沿用已校验的布线和叠层。"""
    from shapely import Point

    from m07_geometry import segment

    datum = record["probe_datum_ref"]
    if not label(datum) or source["rigor_level"] not in ("L2", "L3"):
        raise ValueError("测试点导出需要 L2/L3 与明确的坐标基准")
    points = []
    excluded = []
    layers = {"top": 1, "bottom": len(source["stack"]["layers"])}
    for item in record["test_points"]:
        net = item["net"]
        if item.get("type") == "coupler":
            excluded.append({"net": net, "evidence": item["coupler_ref"]})
            continue
        if item.get("type", "pad") != "pad":
            raise ValueError("未识别测试点类型，不能作为弹簧针接触点")
        side = item.get("side")
        coord = item["xy"]
        if side not in layers or not label(item.get("access_ref")):
            raise ValueError("缺少测试点板面或裸铜可接触依据")
        route = source["routes"].get(net)
        if not route or not (
            any(
                t["layer"] == layers[side]
                and segment(t)[0].distance(Point(coord)) < 1e-6
                for t in route["tracks"]
            )
            or any(
                p["layer"] == layers[side] and p["xy"] == coord for p in route["pads"]
            )
        ):
            raise ValueError("测试点所在板面缺少同网走线或焊盘")
        points.append(
            {
                key: item[key]
                for key in ("net", "xy", "side", "diameter_mm", "access_ref", "ict")
            }
        )
    data = {"datum": datum, "points": points, "excluded_couplers": excluded}
    validate(data)
    return data


def validate(data):
    if (
        not isinstance(data, dict)
        or not label(data.get("datum"))
        or not isinstance(data.get("points"), list)
        or not data["points"]
    ):
        raise ValueError("缺少 M08 测试点或坐标基准")
    seen = []
    for point in data["points"]:
        if not isinstance(point, dict):
            raise TypeError("测试点格式错误")
        coord = point.get("xy")
        diameter = point.get("diameter_mm")
        if (
            point.get("ict") is not True
            or not label(point.get("net"))
            or not label(point.get("access_ref"))
            or point.get("side") not in ("top", "bottom")
            or not number(diameter)
            or diameter < 1
            or not isinstance(coord, list)
            or len(coord) != 2
            or not all(number(x) for x in coord)
        ):
            raise ValueError("测试点参数不完整")
        if any(
            point["side"] == old["side"]
            and math.dist(coord, old["xy"]) < (diameter + old["diameter_mm"]) / 2
            for old in seen
        ):
            raise ValueError("同面测试点重叠")
        seen.append(point)


def files(state):
    if state["rigor_level"] not in ("L2", "L3"):
        raise ValueError("仅 L2/L3 支持测试点交付")
    finish = state["finishing"]
    data = finish["handoff"]["M11"].get("probes")
    validate(data)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["Index", "Net", "Side", "X_mm", "Y_mm", "Diameter_mm"])
    for index, point in enumerate(data["points"], 1):
        net = point["net"]
        # 防止表格程序执行公式。原始网名保留在同序 JSON 中。
        if net.lstrip().startswith(("=", "+", "-", "@")):
            net = "'" + net
        writer.writerow([index, net, point["side"], *point["xy"], point["diameter_mm"]])
    guide = {
        **data,
        "pcb_uuid": state["drc_review"]["pcb_uuid"],
        "finish_digest": finish["finish_digest"],
        "data_kind": finish["data_kind"],
        "units": "mm",
        "notice": "单板 PCB 原坐标。底面未镜像，未转换为治具坐标。仅供评审，须核对裸铜、针距、行程、支撑、限高和压合干涉。",
    }
    return {
        FILES[0]: stream.getvalue().encode("utf-8-sig"),
        FILES[1]: (
            json.dumps(
                guide, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
            )
            + "\n"
        ).encode(),
    }


def verify(folder, names, prefix, selected, state):
    expected = files(state) if "dft" in selected else {}
    for suffix in FILES:
        name = prefix + suffix
        if (name in names) != (suffix in expected) or (
            suffix in expected and (folder / name).read_bytes() != expected[suffix]
        ):
            raise ValueError("测试点选择或坐标与 M08 不一致")
