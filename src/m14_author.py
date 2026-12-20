"""纯数据 authoring 声明、版本化作者库与 autoNC 决策。"""

import ast
import re

from m05 import prerequisites
from m10 import digest

SEED = {
    "USB_TYPE_A": {
        "version": 1,
        "ref": "J3",
        "pins": {
            "1": "5V",
            "2": "USB_DM_S",
            "3": "USB_DP_S",
            "4": "GND",
            "5": "GND",
            **{str(i): "SHIELD" for i in range(6, 11)},
        },
        "labels": {"1": "VBUS", "2": "D-", "3": "D+", "6-10": "屏蔽"},
    }
}


def declaration(path):
    raw = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(raw)
    statements = tree.body[1:] if ast.get_docstring(tree) is not None else tree.body
    if len(statements) != 1 or not isinstance(statements[0], ast.Assign):
        raise ValueError("authoring 脚本只允许 BOARD 字面量声明")
    assignment = statements[0]
    if (
        len(assignment.targets) != 1
        or getattr(assignment.targets[0], "id", None) != "BOARD"
    ):
        raise ValueError("需声明 BOARD")
    for node in ast.walk(assignment.value):
        if isinstance(node, ast.Dict):
            keys = [ast.literal_eval(k) for k in node.keys]
            if len(set(keys)) != len(keys) or not all(isinstance(k, str) for k in keys):
                raise ValueError("字典字段或引脚编号重复或非字符串")
    board = ast.literal_eval(assignment.value)
    if (
        not re.fullmatch(r"[\w-]+", board["board"])
        or path.name != f"build-{board['board']}-authoring.py"
        or not board["version"]
    ):
        raise ValueError("板名、脚本名或版本无效")
    return board, digest(raw)


def resolve_pin(site, kind, net, rule, networks):
    forced = kind.lower() in ("nc", "no_connect")
    if forced and net:
        raise ValueError(site + " 手册 NC 脚接入网络")
    if net and not rule:
        return net, None
    rule = rule or {}
    action = rule.get("action", "NC" if forced else None)
    if action == "NC":
        if net or kind.lower() in ("input", "power_in"):
            raise ValueError(site + " 存在连网或需要确定电平")
        return None, {"pin": site, "action": "NC", "nc": True}
    if forced or action not in ("上拉", "下拉", "接地") or not rule.get("basis"):
        raise ValueError(site + " 未用脚处理依据不足")
    target = rule["net"]
    if (net and target != net) or target not in networks:
        raise ValueError(site + " 偏置与网络不符")
    if action == "接地" and networks[target]["kind"] != "ground":
        raise ValueError(site + " 接地目标无效")
    if action != "接地" and not rule.get("resistor"):
        raise ValueError(site + " 缺少偏置电阻")
    return target, {"pin": site, **rule, "nc": False}


def generate(board, state):
    manual, sch, pre = [
        state[k] for k in ("manual_review", "schematic", "pcb_preflight")
    ]
    if any(
        x.get("review_ready") is not True
        or x.get("issues")
        or x["data_kind"] != board["data_kind"]
        for x in (manual, sch, pre)
    ):
        raise ValueError("M03、M04 或 M05 尚未放行")
    source = pre["handoff"]["M06"]
    gate = prerequisites(sch, source.get("power_review") or {})
    if gate:
        raise ValueError(gate)
    h = sch["handoff"]
    if (
        not state["cli_probe"]["capabilities"]
        or manual["proposal_id"] != h["proposal_id"]
        or set(state["requirements_baseline"]) != set(board["requirements"])
        or sch["fingerprint"] != pre["fingerprint"]
        or board["board"] != h["board"]
        or state["rigor_level"] != source["rigor_level"]
        or not board["requirements"]
        or set(board["requirements"]) != set(sch["req_coverage"])
        or not all(sch["req_coverage"].values())
        or any(
            h[k] != source[k]
            for k in (
                "board",
                "pin_nets",
                "packages",
                "rigor_level",
                "networks",
                "placement_rules",
            )
        )
        or h["networks"] != board["networks"]
        or set(h["packages"]) != set(board["components"])
    ):
        raise ValueError("REQ、能力、原理图或 PCB 交接不一致")
    decisions = []
    nets = {}
    library = {}
    for ref, component in board["components"].items():
        code = component["code"]
        entry = manual["library_checks"][code]
        notes = manual["handoff"]["M04"].get(code)
        if (
            entry["ok"] is not True
            or not notes
            or not notes.get("summary")
            or not notes.get("notes", {}).get("未用引脚处理")
        ):
            raise ValueError(code + " 缺少 M03 手册要点或逐脚校验")
        types = {p["number"]: p["datasheet_type"] for p in entry["pins"] if p["ok"]}
        if (
            len(types) != len(entry["pins"])
            or set(types) != set(component["pins"])
            or component["package"] != h["packages"][ref]
        ):
            raise ValueError(ref + " 引脚或封装不符")
        if code in SEED and (
            SEED[code]["pins"] != component["pins"] or SEED[code]["ref"] != ref
        ):
            raise ValueError("USB_TYPE_A 种子映射不一致")
        item = {
            "code": code,
            "package": component["package"],
            "manual": notes,
            "types": types,
        }
        if code in library and library[code]["version"] != digest(item):
            raise ValueError("同一器件编码存在不同封装或手册")
        library[code] = {**item, "version": digest(item)}
        nets[ref] = {}
        for number, net in component["pins"].items():
            site = ref + "." + number
            rule = component.get("unused", {}).get(number)
            resolved, row = resolve_pin(
                site, types[number], net, rule, board["networks"]
            )
            if resolved and resolved not in board["networks"]:
                raise ValueError(site + " 网络未声明")
            nets[ref][number] = resolved
            if row:
                row["manual"] = notes["notes"]["未用引脚处理"]
                decisions.append(row)
    for row in decisions:
        if row["action"] in ("上拉", "下拉"):
            bias = list(nets[row["resistor"]].values())
            rail = "power" if row["action"] == "上拉" else "ground"
            if (
                len(bias) != 2
                or row["net"] not in bias
                or not any(
                    n != row["net"] and board["networks"].get(n, {}).get("kind") == rail
                    for n in bias
                )
            ):
                raise ValueError("上拉或下拉未接至指定电源或地")
    nc = sorted(r["pin"] for r in decisions if r["nc"])
    if nets != h["pin_nets"] or nc != sorted(sch["nc_pins"]):
        raise ValueError("生成的逐脚网表或 NC 与 M04 不一致")
    return {
        **({"wiring": h["wiring"]} if "wiring" in h else {}),
        "pin_nets": nets,
        "packages": h["packages"],
        "networks": board["networks"],
        "auto_nc": {
            "pins": nc,
            "fingerprint": sch["fingerprint"],
            "decisions": decisions,
        },
        "library": library,
        "requirements": sch["req_coverage"],
        "pcb": pre,
    }
