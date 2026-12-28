"""比较同板两版 M04 交接，给出引脚、网络和封装的复核范围。"""

import argparse
import json
from pathlib import Path

from m02 import ROOT, read_json
from m10 import digest


def extract(data):
    sch = data.get("schematic", data)
    h = sch.get("handoff") or {}
    if (
        not sch.get("fingerprint")
        or not h.get("board")
        or not h.get("pin_nets")
        or set(h["pin_nets"]) != set(h.get("packages", {}))
    ):
        raise ValueError("缺少 M04 版本、板名、逐脚网表或封装")
    return sch, h


def compare(old, new):
    a, x = extract(old)
    b, y = extract(new)
    if x["board"] != y["board"] or a.get("data_kind") != b.get("data_kind"):
        raise ValueError("禁止混用不同板或案例与工程")
    pins = []
    packages = []
    touched = set()
    refs = set()
    for ref in sorted(set(x["packages"]) | set(y["packages"])):
        before, after = [h["packages"].get(ref) for h in (x, y)]
        left, right = [h["pin_nets"].get(ref, {}) for h in (x, y)]
        if before != after:
            packages.append({"ref": ref, "before": before, "after": after})
            touched.update([*left.values(), *right.values()])
            refs.add(ref)
        for pin in sorted(set(left) | set(right)):
            if pin not in left or pin not in right or left[pin] != right[pin]:
                pins.append(
                    {
                        "ref": ref,
                        "pin": pin,
                        "before": left.get(pin, "无此脚"),
                        "after": right.get(pin, "无此脚"),
                    }
                )
                touched.update([left.get(pin), right.get(pin)])
                refs.add(ref)
    touched.discard(None)

    def endpoints(h):
        table = {net: [] for net in sorted(touched)}
        for ref, row in sorted(h["pin_nets"].items()):
            for num, net in sorted(row.items()):
                if net in touched:
                    table[net].append(f"{ref}.{num}")
                    refs.add(ref)
        return table

    old_nets, new_nets = endpoints(x), endpoints(y)
    return {
        "board": x["board"],
        "baseline": a["fingerprint"],
        "candidate": b["fingerprint"],
        "comparison": digest([x, y]),
        "packages": packages,
        "pins": pins,
        "nets_before": old_nets,
        "nets_after": new_nets,
        "review_refs": sorted(refs),
        "limits": "仅对比位号、引脚连接和封装。需另核参数、位置、走线、仿真与 ERC/DRC。",
    }


def compare_pin_snapshots(before, after):
    """比较两次官方 API 快照。用图页、器件引脚和实放焊盘区分 NC 与缺脚。

    输出仅供 ECO 复核。发现跨端冲突时仍列出原理图变化，同时保留各自未决项。
    """
    from assembly_review import devices
    from native_checks import name, require
    from pin_inventory import audit_pin_inventory

    def prepare(data):
        fields = (
            "board",
            "schematic",
            "pcb",
            "manifest",
            "snapshots",
            "placements",
            "data_kind",
        )
        require(
            isinstance(data, dict) and all(k in data for k in fields),
            "两版均需完整图页、网表和焊盘快照",
        )
        board = name(data["board"], "板标识")
        kind = name(data["data_kind"], "证据类型")
        inventory = audit_pin_inventory(
            data["schematic"],
            data["pcb"],
            data["manifest"],
            data["snapshots"],
            data["placements"],
            no_pins=data.get("no_pins"),
            single_reads=data.get("single_reads"),
            include_details=True,
        )
        parts = devices(data["schematic"])
        table = {r: {} for r in parts}
        for _, ref, pin, _, nc, net, other, *_ in inventory.pop("details"):
            require(
                (not nc and net) or (nc and not net and not other),
                f"{ref}.{pin} 的连接状态不能确定，禁止把断线或冲突写成 NC",
            )
            table[ref][pin] = None if nc else net
        entry = {
            "board": board,
            "pin_nets": table,
            "packages": {r: v["FOOTPRINT"] for r, v in parts.items()},
        }
        return {
            "handoff": entry,
            "data_kind": kind,
            "fingerprint": digest([entry, inventory, data["schematic"], data["pcb"]]),
        }, inventory

    old, left = prepare(before)
    new, right = prepare(after)
    result = compare(old, new)
    for row in result["pins"]:
        for key, entry in (("before", old), ("after", new)):
            pins = entry["handoff"]["pin_nets"].get(row["ref"], {})
            row[key + "_state"] = (
                "缺脚"
                if row["pin"] not in pins
                else ("NC" if pins[row["pin"]] is None else "已连接")
            )
    result.update(
        {
            "inventory_before": left,
            "inventory_after": right,
            "release": False,
            "interpretation": "引脚变化取原理图。null 为图上确认的 NC。跨端差异与单脚抽查冲突见相应清单。",
        }
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    args = parser.parse_args()
    paths = [p.resolve(strict=True) for p in (args.old, args.new)]
    if any(not p.is_relative_to(ROOT) for p in paths):
        parser.error("输入须在仓库内")
    result = compare(*(read_json(p) for p in paths))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
