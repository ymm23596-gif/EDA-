"""S2 · K19 设计预检，独立于实验室 EMC 结论。"""

import argparse
import controller
import json
import re
from pathlib import Path

from s1 import ROOT, key, num, text

CASE = ROOT / "tests/case-19-s2-emc"
RISKS = (
    "开关节点热环路",
    "晶振",
    "接口线缆",
    "地分割边界",
    "高阻敏感信号",
    "机壳缝隙开孔",
)
PROFILES = {
    "电源输入": {"保护链": ["GDT", "MOV", "TVS"]},
    "AC/DC": {"保护链": ["GDT", "MOV", "TVS"], "共模并压敏": True},
    "RS485": {"入口": ["GDT", "TVS"], "串阻Ω": 22, "磁珠Ω@100MHz": 600},
    "CAN": {"入口": ["GDT", "TVS"], "串阻Ω": 22, "磁珠Ω@100MHz": 600},
    "电机": {"吸收Ω": 10, "吸收nF": 1, "母线μF": [0.1, 10]},
    "其它": {},
}


def require(ok, msg):
    if not ok:
        raise ValueError("S2 " + msg)


def triggers(state, layout=None):
    pcb = state.get("pcb_preflight") or {}
    source = (pcb.get("handoff") or {}).get("M06", {})
    timing = source.get("timing", {})
    flags = set()
    if "emc" in (pcb.get("handoff") or {}).get("M07", {}).get("S6", {}).get("active", []):
        flags.add("S6 电磁调试")
    if state.get("rigor_level") == "L3" or source.get("rigor_level") == "L3":
        flags.add("L3")
    if (
        pcb.get("high_speed")
        or timing.get("high_speed")
        or timing.get("max_mhz", 0) >= 5
        or timing.get("rise_ns", 99) < 5
        or timing.get("rate_gbps", 0) >= 5
    ):
        flags.add("高速")
    for net in source.get("networks", {}).values():
        if (
            net.get("controlled")
            or net.get("high_speed")
            or net.get("kind") in ("rf", "differential")
        ):
            flags.add("高速")
        from s4 import detect
        if net.get("interface") or detect(net):
            flags.add("接口")
    if any(
        re.fullmatch(r"(J|CN|USB|CON|P)\d+", r, re.IGNORECASE)
        for r in source.get("packages", {})
    ) or any(
        p.get("role") == "connector" for p in (layout or {}).get("parts", {}).values()
    ):
        flags.add("接口")

    def scan(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if v and k in (
                    "interface",
                    "interfaces",
                    "high_speed",
                    "emc_certification",
                ):
                    flags.add(
                        {"high_speed": "高速", "emc_certification": "EMC认证"}.get(
                            k, "接口"
                        )
                    )
                scan(v)
        elif isinstance(x, list):
            for child in x:
                scan(child)
        elif isinstance(x, str):
            if re.search(r"EMC|电磁兼容", x, re.IGNORECASE):
                flags.add("EMC认证")
            if re.search(
                r"接口|RS-?485|USB|\bCAN\b|以太网|HDMI|UART|SPI|I2C", x, re.IGNORECASE
            ):
                flags.add("接口")
            if "高速" in x:
                flags.add("高速")

    scan(state.get("requirements_baseline"))
    scan(state.get("emc_scope"))
    scan(
        {
            k: state.get(k)
            for k in ("interface", "interfaces", "emc_certification", "high_speed")
        }
    )
    if state.get("s2") or "S2" in state.get("active_special_packs", []):
        flags.add("S2")
    return sorted(flags)


def advice(mhz, events):
    tips = []
    if 30 <= mhz <= 100:
        tips.append("复核共模电感及 Y 电容，涉及安规时回查 S1")
    if mhz > 100:
        tips.append("复核磁珠或穿心电容及寄生谐振")
    if mhz > 200:
        tips.append("评估时钟和数据线磁珠，复核信号完整性")
    if "浪涌失败" in events:
        tips.append("核查通流量与多级配合，评估升级或并联均流")
    if "静电复位" in events:
        tips.append("核查复位线 TVS、RC 和回流路径，复验复位时序")
    return tips


def positive(x):
    require(num(x) > 0, "正值参数无效")
    return x


def inspect(state, p, layout=None, routing=None):
    pcb = state["pcb_preflight"]
    s = pcb["handoff"]["M06"]
    require(
        pcb["review_ready"] is True
        and pcb["data_kind"] == p["data_kind"]
        and p["pcb_uuid"] == s["pcb_uuid"]
        and p["fingerprint"] == pcb["fingerprint"]
        and state["rigor_level"] == s["rigor_level"],
        "M05 版本、来源或等级不符",
    )
    reasons = triggers(state, layout)
    issues = []

    def test(ok, msg):
        if not ok:
            issues.append(msg)

    require(
        all(
            text(p[k])
            for k in (
                "reviewer",
                "noise",
                "return_path",
                "tolerance",
                "suppression",
                "conducted",
                "radiated",
                "immunity",
                "grounding",
                "dm_filter",
                "cm_filter",
                "shield",
                "zone_ref",
            )
        ),
        "三问、防护、滤波或分区依据不全",
    )
    require(all(text(p["risks"].get(k)) for k in RISKS), "六类风险区需逐项说明")
    if "EMC认证" in reasons:
        require(
            text(p.get("standard")) and text(p.get("test_plan")),
            "缺 EMC 标准与验证计划",
        )
    mhz = positive(p["max_noise_mhz"])
    test(mhz >= s["timing"]["max_mhz"], "频段未覆盖 M05 最高频率")
    if mhz > 100:
        test(text(p.get("hf_review")), "缺高频谐振复核")
    seam_limit = None
    if p["metal_case"] is True:
        seam_limit = positive(p["propagation_m_s"]) / (mhz * 1e6) * 1000 / 20
        test(
            p["earthed"] is True and num(p["seam_mm"]) < seam_limit,
            "机箱接地或缝隙不满足 λ/20",
        )
    else:
        require(p["metal_case"] is False and text(p["case_na"]), "机箱适用性不明")
    if layout is not None:
        require(
            layout["pcb_uuid"] == p["pcb_uuid"]
            and layout["fingerprint"] == p["fingerprint"]
            and layout["data_kind"] == p["data_kind"],
            "布局错版",
        )
        from m06 import polygon

        bodies = {ref: polygon(item["body"]) for ref, item in layout["parts"].items()}
    if routing is not None:
        require(
            routing["pcb_uuid"] == p["pcb_uuid"]
            and routing["data_kind"] == p["data_kind"],
            "走线错版",
        )
    if p["shield_can"] is True:
        test(
            p["short_feet"] is True and num(p["foot_count"]) >= positive(p["min_feet"]),
            "屏蔽罩接地脚数量或长度待核",
        )
    else:
        require(p["shield_can"] is False and text(p["shield_na"]), "缺屏蔽罩适用性说明")
    if p["noisy"] or p["clean"]:
        require(
            p["noisy"] and p["clean"] and text(p["separation_basis"]),
            "缺少分区或间距依据",
        )
        require(
            set(p["noisy"]).isdisjoint(p["clean"])
            and set(p["noisy"] + p["clean"]) <= set(s["packages"]),
            "分区引用异常",
        )
        if layout is not None:
            separation = min(
                bodies[a].distance(bodies[b]) for a in p["noisy"] for b in p["clean"]
            )
            test(separation >= positive(p["zone_min_mm"]), "干净区与噪声区间距不足")
    else:
        require(text(p["zone_na"]), "需说明分区不适用依据")
    require(p["derating"] or text(p.get("derating_na")), "缺降额核查")
    for row in p["derating"]:
        require(
            row["ref"] in s["packages"] and text(row["basis"]), "降额位号或手册依据不明"
        )
        cap = {"使用率≤80%": 0.8, "降额80%": 0.2}.get(row["policy"])
        require(cap is not None, "须明确 80% 的项目含义")
        test(
            num(row["load"]) <= positive(row["rating"]) * cap,
            row["ref"] + " 超出降额限值",
        )
    ports = p["ports"]
    connectors = {
        ref
        for ref, x in (layout or {}).get("parts", {}).items()
        if x["role"] == "connector"
    }
    require(connectors <= {x["ref"] for x in ports}, "接口清单遗漏连接器")
    if "接口" in reasons:
        require(ports, "缺少接口检查清单")
    metrics = []
    for port in ports:
        ref = port["ref"]
        kind = port["kind"]
        require(
            ref in s["packages"] and kind in PROFILES and text(port["basis"]),
            "接口或适用依据无效",
        )
        if port["shielded"] is True:
            test(
                port["termination"] == "360°" and port["pigtail"] is False,
                ref + " 屏蔽端接异常",
            )
        else:
            require(
                port["shielded"] is False and text(port["shield_na"]),
                "缺电缆适用性说明",
            )
        if kind == "AC/DC":
            test(num(port["y1_pe_mm"]) > 3, ref + " Y1 与保护地间距不足")
        for k, v in PROFILES[kind].items():
            test(port["values"].get(k) == v, ref + " K19 待复核 " + k)
        if kind == "其它":
            require(text(port["protection"]), "缺接口防护分析")
        if not port["filters"]:
            require(text(port.get("filter_na")), "缺滤波适用性依据")
        for item in port["filters"]:
            component = item["ref"]
            a, b = item["before"], item["after"]
            require(
                ref != component
                and a != b
                and a in s["pin_nets"][ref].values()
                and {a, b} <= set(s["pin_nets"][component].values()),
                "接口与滤波网络不符",
            )
            if layout is not None:
                gap = bodies[ref].distance(bodies[component])
                metrics.append(
                    {"filter": component, "port": ref, "gap_mm": round(gap, 5)}
                )
                test(gap <= positive(item["max_mm"]), component + " 滤波器件距接口过远")
            if routing is not None:
                check_filter(routing["routes"], a, b, issues)
    require(p["sensitive"] or text(p.get("sensitive_na")), "缺敏感网络适用性说明")
    for row in p["sensitive"]:
        a, b = row["power"], row["signal"]
        require(
            a != b
            and {a, b} <= set(s["networks"])
            and s["networks"][a]["kind"] == "power",
            "电源或敏感网络不符",
        )
        if routing is not None:
            gap = min(
                x.distance(y) - wx - wy
                for _, x, wx in segments(routing["routes"], a)
                for _, y, wy in segments(routing["routes"], b)
            )
            metrics.append({"pair": [a, b], "projected_gap_mm": round(gap, 5)})
            test(
                gap >= 10
                or (
                    row.get("ground_isolation") is True and text(row.get("copper_ref"))
                ),
                a + "/" + b + " 间距不足且缺地铜隔离证据",
            )
    return {
        "triggers": reasons,
        "metrics": metrics,
        "seam_limit_mm": seam_limit,
        "issues": issues,
        "ready": not issues,
        "advice": advice(mhz, p["events"]),
        "certified": False,
        "lab": "未验证",
    }


def segments(routes, net):
    from shapely.geometry import LineString

    route = routes[net]
    require(route["tracks"], net + " 无可核对走线")
    result = []
    for t in route["tracks"]:
        line = LineString([t["a"], t["b"]])
        require(
            line.is_valid and line.length > 0 and not t.get("arc"), "需要可验证的直线段"
        )
        result.append((t["layer"], line, positive(t["width"]) / 2))
    return result


def check_filter(routes, a, b, issues):
    for layer, line, _ in segments(routes, a):
        for other, path, _ in segments(routes, b):
            if layer != other:
                continue
            start, end = line.coords
            dx, dy = end[0] - start[0], end[1] - start[1]
            p, q = path.coords
            if abs(dx * (q[1] - p[1]) - dy * (q[0] - p[0])) > 1e-8:
                continue
            lo, hi = sorted(
                ((x - start[0]) * dx + (y - start[1]) * dy) / line.length
                for x, y in (p, q)
            )
            if min(line.length, hi) - max(0, lo) > 1e-8:
                issues.append(a + "/" + b + " 滤波前后同层平行重叠，需复核")
                return


def baseline(state):
    return key(
        [
            state["requirements_baseline"],
            state["pcb_preflight"],
            state["rigor_level"],
            state.get("emc_scope"),
        ]
    )


def load(path):
    return controller.loads(path.read_text(encoding="utf-8-sig"))


def profile(state):
    reg = state.get("s2") or {}
    require(
        reg.get("file") and reg.get("baseline") == baseline(state),
        "等待同版 M05 的 S2 工程登记",
    )
    path = (ROOT / reg["file"]).resolve()
    require(path.is_relative_to((ROOT / "projects").resolve()), "EMC 资料路径越界")
    p = load(path)
    require(
        p["data_kind"] == "project" and key(p) == reg["digest"],
        "EMC 表已修改或来源不符",
    )
    return p


def guard(state, stage, record, layout=None):
    if stage == 6:
        layout = record
    if not triggers(state, layout):
        return None
    p = profile(state)
    if stage == 7 and layout is None:
        require(
            (state["layout"].get("S2") or {}).get("profile_id") == key(p),
            "S2 已变化，须重新检查布局",
        )
    result = inspect(state, p, layout, record if stage == 7 else None)
    require(result["ready"], "、".join(result["issues"]))
    result["profile_id"] = key(p)
    return result


def release(state):
    if not triggers(state):
        return None
    p = profile(state)
    for item in ("layout", "routing"):
        review = state[item].get("S2") or {}
        require(
            review.get("ready") is True and review.get("profile_id") == key(p),
            "缺同版 S2 布局或布线复核",
        )
    return state["routing"]["S2"]


def example():
    d = load(CASE / "input.json")
    return inspect(d["state"], d["profile"], d["layout"], d["routing"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--example", action="store_true")
    parser.add_argument("--register", type=Path)
    args = parser.parse_args()
    if args.example:
        require(not args.register, "案例不得登记到工程")
        result = example()
    else:
        from m11 import STATE, save_state

        state = load(STATE)
        if not args.register:
            print(json.dumps(triggers(state), ensure_ascii=False))
            return
        path = args.register.resolve()
        require(
            path.is_relative_to((ROOT / "projects").resolve()), "资料须位于 projects 内"
        )
        p = load(path)
        require(
            p["data_kind"] == "project" and state.get("requirements_baseline"),
            "需要工程输入与需求基线",
        )
        result = inspect(state, p)
        if result["ready"]:
            new = dict(
                state,
                s2={
                    "file": path.relative_to(ROOT).as_posix(),
                    "digest": key(p),
                    "baseline": baseline(state),
                },
                active_special_packs=sorted(
                    set(state.get("active_special_packs", [])) | {"S2"}
                ),
            )
            from m13_runtime import write_session
            with write_session():
                save_state(state, new)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["ready"]:
        raise SystemExit(2)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise SystemExit("S2 暂停 " + str(exc)) from exc
