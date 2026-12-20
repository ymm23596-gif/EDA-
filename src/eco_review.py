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
