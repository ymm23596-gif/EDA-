"""K18 项目预检。使用已复核的标准查表值及设计记录，不代替认证。"""

import argparse
import hashlib
import controller
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "tests/case-18-s1-safety"
FLAGS = ("mains", "high_voltage", "isolation")
ITE = {
    "保险丝前L-N": 2.5,
    "L/N-PE": 2.5,
    "AC-DC": 2,
    "一次地-PE": 4,
    "一次-二次": 4,
    "二次侧间": 0.5,
    "二次地-PE": 2,
    "变压器两级": 8,
}
TABLE = {50: (0.8, 1.5), 100: (1, 1.7), 250: (1.5, 3), 600: (3, 5.5)}
STANDARDS = {"医疗": "60601", "家电": "60335", "ITE": "62368-1"}
PARTS = {"保险丝", "X电容", "Y电容", "隔离变压器", "光耦"}


def key(obj):
    return hashlib.sha256(
        json.dumps(
            obj,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def require(ok, msg):
    if not ok:
        raise ValueError("S1 " + msg)


def num(value):
    require(
        type(value) in (int, float) and math.isfinite(value) and value >= 0,
        "数值须有限且非负",
    )
    return value


def text(value):
    return isinstance(value, str) and bool(value.strip())


def triggers(state, record=None):
    scope = state.get("safety_scope") or {}
    nets = ((state.get("schematic") or {}).get("handoff") or {}).get("networks", {})
    r = record or {}
    for obj in (scope,state,r):
        for k in FLAGS:
            if k in obj and type(obj[k]) is not bool:
                raise ValueError("安规标记必须为明确布尔值 "+k)
    flags = {
        k
        for k in FLAGS
        if scope.get(k) is True or state.get(k) is True or r.get(k) is True
    }

    def scan(value):
        if isinstance(value, dict):
            flags.update(k for k in FLAGS if value.get(k) is True)
            for v in value.values():
                scan(v)
        elif isinstance(value, list):
            for child in value:
                scan(child)
        elif isinstance(value, str):
            for token, flag in (
                ("市电", "mains"),
                ("高压", "high_voltage"),
                ("隔离", "isolation"),
            ):
                import re
                english={"mains":"mains","high_voltage":r"high[ _-]?voltage","isolation":"galvanic isolation"}
                if (token in value or re.search(r"\b"+english[flag]+r"\b",value,re.I)) and scope.get(flag) is not False:
                    flags.add(flag)

    scan(state.get("requirements_baseline"))
    if (((state.get("schematic") or {}).get("handoff") or {}).get("isolation") is True):
        flags.add("isolation")
    if state.get("rigor_level") == "L3":
        flags.add("L3")
    if any(
        n.get("high_voltage") for n in [*nets.values(), *r.get("nets", {}).values()]
    ):
        flags.add("high_voltage")
    if "S1" in state.get("active_special_packs", []):
        flags.add("S1")
    return sorted(flags)


def floors(pair, ite):
    voltage = num(pair["voltage_v"])
    require(voltage > 0 and text(pair["table_ref"]), "缺少电压或项目查表依据")
    air, surface = next((v for k, v in TABLE.items() if voltage <= k), (0, 0))
    if voltage > 600:
        require(text(pair.get("extended_ref")), "超出 K18 通用电压档，禁止外推")
    role = pair["role"]
    require(role in ITE or role == "其它", "未识别绝缘边界")
    if ite:
        air = max(air, ITE.get(role, 0))
        if role == "一次-二次":
            surface = max(surface, 6.4)
    if pair["hv_class"] is True:
        air, surface = max(air, 3), max(surface, 6)
    require(type(pair["hv_class"]) is bool, "高压类别不明")
    limits = pair["required_mm"]
    require(all(num(limits[k]) > 0 for k in ("air", "surface")), "缺项目间距")
    air = max(air, limits["air"])
    return {
        "air": air,
        "surface": max(air, surface, limits["surface"]),
        "solid": num(limits["solid"]),
    }


def assess(p, stage):
    require(stage in range(4, 12), "阶段无效")
    issues = []

    def test(ok, why):
        if not ok:
            issues.append(why)

    scope = p["scope"]
    require(all(type(scope[k]) is bool for k in (*FLAGS, "pe")), "适用范围不完整")
    for k in (*FLAGS, "pe"):
        if not scope[k]:
            require(text(scope["exclusions"].get(k)), k + " 缺不适用依据")
    require(
        all(
            text(p[k])
            for k in (
                "standard",
                "edition",
                "reviewer",
                "insulation",
                "material_group",
                "overvoltage",
                "conditions_ref",
                "bom_ref",
            )
        ),
        "缺少查表条件或审核人",
    )
    require(
        num(p["working_v"]) > 0
        and num(p["altitude_m"]) >= 0
        and type(p["pollution"]) is int
        and p["pollution"] in range(1, 5),
        "工况不完整",
    )
    family = p["family"]
    require(family in STANDARDS or family == "其它", "产品类别不明")
    require(STANDARDS.get(family, "") in p["standard"], "标准与产品类别不匹配")
    ite = family == "ITE" and p["pollution"] == 2
    rules = {}
    require(p["pairs"], "不能以空表放行")
    for pair in p["pairs"]:
        name = pair["name"]
        require(
            text(name)
            and name not in rules
            and len(set(pair["nets"])) == 2
            and len(pair["nets"]) == 2,
            "网络对重复或无效",
        )
        limits = rules[name] = floors(pair, ite)
        if not limits["solid"]:
            require(text(pair.get("solid_na")), name + " 缺固体绝缘依据")
        if stage >= 5:
            require(text(pair["rule_ref"]), name + " 缺 EDA 规则类依据")
            for k in ("air", "surface"):
                test(num(pair["rule_mm"][k]) >= limits[k], name + " 规则不足 " + k)
        if stage >= 7:
            require(text(pair["path_ref"]), name + " 缺最短路径复核")
            for k, v in limits.items():
                test(num(pair["actual_mm"][k]) >= v, name + " 距离不足 " + k)
            test(
                pair["actual_mm"]["surface"] >= pair["actual_mm"]["air"],
                name + " 表面路径短于间隙，复核测量",
            )
    if any(x["role"] in ("一次-二次", "变压器两级") for x in p["pairs"]):
        test(scope["isolation"], "遗漏隔离范围")
    if scope["isolation"]:
        test(any(x["role"] == "一次-二次" for x in p["pairs"]), "遗漏一次与二次边界")
    if scope["high_voltage"] or scope["mains"]:
        test(any(x["hv_class"] for x in p["pairs"]), "缺高压规则类")
    parts = p["parts"]
    require(len({c["ref"] for c in parts}) == len(parts), "安规器件位号重复")
    if scope["mains"]:
        test(any(c["kind"] == "保险丝" for c in parts), "缺输入保险丝")
    for c in parts:
        ref = c["ref"]
        k = c["kind"]
        require(text(ref) and k in PARTS, "器件分类无效")
        test(text(c["certificate"]) and c["verified"] is True, ref + " 认证待核")
        if k == "保险丝":
            test(
                c["agency"] in ("UL", "TUV", "VDE") and text(c["rating"]),
                ref + " 额定值或认证机构",
            )
            if stage >= 6:
                test(c["near_input"] is True, ref + " 未靠近输入")
            if stage >= 8:
                test(
                    "FUSE" in c["legend"] and c["rating"] in c["legend"],
                    ref + " 丝印缺失",
                )
        if k == "光耦":
            test(num(c["vac"]) >= 5000, ref + " 隔离额定值")
        if k == "Y电容" and c["crosses"]:
            test(
                c["class"] == "Y1" and num(c["impulse_kv"]) >= 8,
                ref + " Y1 等级或脉冲额定值",
            )
    for cap in p["primary_caps"]:
        if num(cap["uf"]) > 0.1:
            test(
                text(cap["discharge_ref"]) and num(cap["v_at_2s"]) <= 60,
                cap["ref"] + " 放电记录不符",
            )
    if scope["pe"]:
        pe = p["pe"]
        test(
            pe["separate"] is True and pe["single_point"] is True,
            "保护地与信号地或单点连接待核",
        )
        if stage >= 7:
            test(num(pe["width_mm"]) >= 3, "保护地线宽不足")
        if stage >= 10:
            test(
                pe["bond"] in ("齿形垫片", "焊接") and text(pe["bond_ref"]),
                "外壳接地依据不全",
            )
    if stage >= 5:
        test(
            p["board"] == "FR-4"
            and p["v0_or_better"] is True
            and text(p["material_ref"]),
            "板材阻燃等级待核",
        )
    if scope["isolation"] and stage >= 6:
        zone = p["barrier"]
        boundaries=[rules[item["name"]]["surface"] for item in p["pairs"] if item["role"]=="一次-二次"]
        # 工程保守下限。隔离带宽度不能代替逐对实查的最短爬电路径。
        minimum=max([6,*boundaries])
        test(
            num(zone["width_mm"]) >= minimum and num(zone["keepout_mm"]) >= 2,
            "隔离带或沿路径禁布不足",
        )
        test(not zone["nonisolated_parts"], "隔离带内存在非隔离器件")
        for slot in zone["slots"]:
            test(
                num(slot["width_mm"]) >= 1
                and num(slot["edge_mm"]) >= 2
                and slot["intact"] is True,
                "开槽不符",
            )
        if stage >= 7:
            test(not zone["tracks"] and zone["overlap"] is False, "跨隔离带走线或重叠")
        if stage >= 8:
            test(not zone["copper"], "隔离带内覆铜")
    if stage >= 8 and any(scope[k] for k in FLAGS):
        for side in ("top", "bottom"):
            test(
                all(t in p["warnings"][side] for t in ("高压", "CAUTION HIGH VOLTAGE")),
                side + " 警示缺失",
            )
    if stage >= 9:
        test(
            p["drc"]["errors"] == 0
            and type(p["drc"]["errors"]) is int
            and text(p["drc"]["ref"]),
            "缺少安规 DRC 零错误记录",
        )
    lab = p.get("lab")
    status = "未验证"
    if lab is not None and stage >= 11:
        require(
            all(text(lab[k]) for k in ("facility", "instrument", "report", "sample"))
            and lab["kind"] == "实测"
            and p["data_kind"] == "project",
            "仅接受可追溯的送检实测记录",
        )
        ok = (
            num(lab["vac"]) >= 3000
            and num(lab["seconds"]) >= 60
            and lab["vdc"] == 500
            and num(lab["megohm"]) > 100
        )
        if scope["pe"]:
            ok = ok and num(lab["pe_ohm"]) <= 0.1
        test(ok, "送检读数未达 K18 基线")
        status = "送检记录满足所列值，待审核" if ok else "记录不符"
    return {
        "stage": f"M{stage:02}",
        "rules_mm": rules,
        "network_pairs": {row["name"]: row["nets"] for row in p["pairs"]},
        "evidence": "输入记录预检，未证明原生规则已设置或取得认证",
        "issues": issues,
        "design_ready": not issues,
        "lab": status,
        "certified": False,
    }


def guard(state, stage, record, *, before_drc=False):
    reasons = triggers(state, record)
    if not reasons:
        return None
    receipt = state.get("s1") or {}
    require(receipt.get("file"), "已触发，等待登记项目安规表")
    profile = load_profile(ROOT / receipt["file"])
    require(
        key(profile) == receipt["digest"] and profile["scope"] == state["safety_scope"],
        "表格已变化，请复核后重新登记",
    )
    require(
        profile["level"] == state["rigor_level"]
        and profile["baseline"] == key(state["requirements_baseline"]),
        "需求或分级已变化",
    )
    require(all(profile["scope"][k] for k in reasons if k in FLAGS), "触发项被排除")
    require(
        profile["inputs"].get(f"M{stage:02}") == key(record),
        "当前阶段输入与送审版本不符",
    )
    result = assess(profile, min(stage, 8) if before_drc else stage)
    require(result["design_ready"], "、".join(result["issues"]))
    nets = (
        record.get("nets", {})
        if stage == 4
        else state["schematic"]["handoff"]["networks"]
    )
    covered = {net for pair in profile["pairs"] for net in pair["nets"]}
    require(
        all(
            any(name in pair["nets"] and pair["hv_class"] for pair in profile["pairs"])
            for name, item in nets.items()
            if item.get("high_voltage")
        ),
        "高压网络未绑定高压规则",
    )
    require(
        covered <= set(nets)
        and all(
            name in covered for name, item in nets.items() if item.get("high_voltage")
        ),
        "安规表与高压网络不匹配",
    )
    refs = {c["ref"] for c in profile["parts"] + profile["primary_caps"]}
    parts = (
        {c["ref"] for page in record["pages"] for c in page["components"]}
        if stage == 4
        else set(state["schematic"]["handoff"]["packages"])
    )
    require(refs <= parts, "安规表器件与原理图位号不符")
    if stage == 5:
        classes = record["rules"].get("K18", {})
        require(
            all(
                text(classes.get(name))
                for name, n in nets.items()
                if n.get("high_voltage")
            ),
            "缺少高压网络规则类",
        )
    if stage == 9 and (profile["scope"]["high_voltage"] or profile["scope"]["mains"]):
        require(record.get("high_voltage") is True, "M09 未启用高压检查")
    if stage == 11:
        result["profile_id"] = key(profile)
    if stage == 11 and not before_drc and profile.get("lab"):
        lab = profile["lab"]
        path = (ROOT / lab["file"]).resolve()
        require(
            path.is_relative_to((ROOT / "projects").resolve())
            and path.is_file()
            and path.stat().st_size
            and hashlib.sha256(path.read_bytes()).hexdigest() == lab["sha256"]
            and lab["version"] == record["version"],
            "送检证据缺失或版本不符",
        )
    return result


def verify_release(state, manifest):
    if not triggers(state):
        return
    receipt = state.get("s1") or {}
    require(receipt.get("file"), "旧发布缺 S1 安规记录")
    profile = load_profile(ROOT / receipt["file"])
    require(
        key(profile) == receipt["digest"] == manifest.get("S1", {}).get("profile_id"),
        "发布安规记录已变化",
    )
    if profile.get("lab"):
        lab = profile["lab"]
        path = (ROOT / lab["file"]).resolve()
        require(
            path.is_relative_to((ROOT / "projects").resolve())
            and path.is_file()
            and hashlib.sha256(path.read_bytes()).hexdigest() == lab["sha256"],
            "送检附件失效",
        )


def load_profile(path):
    path = path.resolve()
    require(
        path.is_relative_to((ROOT / "projects").resolve()), "安规表必须位于 projects 内"
    )
    p = controller.loads(path.read_text(encoding="utf-8-sig"))
    require(p["data_kind"] == "project", "模拟记录禁止工程使用")
    return p


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--example", action="store_true")
    parser.add_argument("--register", type=Path)
    parser.add_argument("--hash", type=Path)
    parser.add_argument("--stage", type=int, default=11, choices=range(4, 12))
    args = parser.parse_args()
    if args.example:
        profile = controller.loads((CASE / "safety.json").read_text(encoding="utf8"))
        require(profile["data_kind"] == "fixture", "案例来源错误")
        print(json.dumps(assess(profile, args.stage), ensure_ascii=False, indent=2))
        return
    from m11 import STATE, read_json, save_state

    state = read_json(STATE)
    if args.hash:
        require(args.hash.resolve().is_relative_to(ROOT), "文件须在仓库内")
        print(key(read_json(args.hash)))
    elif args.register:
        p = load_profile(args.register)
        require(
            state.get("requirements_baseline")
            and p["baseline"] == key(state["requirements_baseline"])
            and p["level"] == state["rigor_level"],
            "请核实需求基线与分级",
        )
        result = assess(p, args.stage)
        updated = dict(
            state,
            safety_scope=p["scope"],
            active_special_packs=sorted(
                set(state.get("active_special_packs", [])) | {"S1"}
            ),
            s1={
                "file": args.register.resolve().relative_to(ROOT).as_posix(),
                "digest": key(p),
            },
        )
        print(json.dumps(result, ensure_ascii=False))
        if result["issues"]:
            raise SystemExit(2)
        require(
            all(
                p["scope"][k]
                for k in triggers(state)
                if k in FLAGS
                and (
                    state.get(k) is True
                    or (state.get("safety_scope") or {}).get(k) is True
                )
            ),
            "不得静默关闭已启用的安规范围",
        )
        from m13_runtime import write_session
        with write_session():
            save_state(state, updated)
    else:
        print(
            json.dumps(
                {
                    "triggers": triggers(state),
                    "baseline": key(state.get("requirements_baseline")),
                },
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, TypeError) as exc:
        raise SystemExit("S1 暂停 " + str(exc)) from exc
