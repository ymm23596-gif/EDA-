"""改版网表差异与影响定位。"""

from engineering import fields, ident, outcome, require


def groups(mapping):
    require(isinstance(mapping, dict) and mapping, "需要逐脚网表")
    nets = {}
    for pin, net in mapping.items():
        ident(pin)
        if net is not None:
            nets.setdefault(ident(net), set()).add(pin)
    require(nets, "网表不含已连接的端点")
    return nets


def branches(source, target):
    found = {}
    for name, pins in source.items():
        names = {target[p] for p in pins if target.get(p) is not None}
        if len(names) > 1:
            found[name] = sorted(names)
    return found


def check(data):
    fields(data, "before after renames", "pin_map protected")
    old, new, renames = data["before"], data["after"], data["renames"]
    a, b = groups(old), groups(new)
    pin_map = data.get("pin_map", {})
    require(
        isinstance(pin_map, dict) and pin_map.keys() <= old.keys(), "重编号来源缺失"
    )
    for pin in pin_map.values():
        require(ident(pin) in new, "重编号目标缺失")
    old = {pin_map.get(pin, pin): net for pin, net in old.items()}
    require(len(old) == len(data["before"]), "重编号覆盖了其它端点")
    a = groups(old)
    require(isinstance(renames, dict), "需要改名映射")
    issues = []
    for source, target in renames.items():
        require(
            ident(source) in a and ident(target) in b and source != target,
            "改名引用无效",
        )
        if a[source] != b[target]:
            issues.append(source + " 改名前后端点不一致")
    protected = []
    if "protected" in data:
        from engineering import unique

        protected = unique(data["protected"])
        require(set(protected) <= a.keys(), "锁定网络未出现在基线")
    broken = [name for name in protected if b.get(name) != a[name]]
    issues.extend(name + " 锁定网络发生变化" for name in broken)
    split = branches(a, new)
    merged = branches(b, old)
    issues.extend(k + " 网络拆分" for k in sorted(split))
    issues.extend(k + " 网络合并" for k in sorted(merged))
    added = sorted(new.keys() - old.keys())
    removed = sorted(old.keys() - new.keys())
    if added or removed:
        issues.append("端点清单变化")
    changed = []
    for pin in sorted(old.keys() & new.keys()):
        if renames.get(old[pin], old[pin]) != new[pin]:
            changed.append({"pin": pin, "from": old[pin], "to": new[pin]})
    if changed:
        issues.append("连接变化或未登记改名")
    return outcome(
        {
            "changed": changed,
            "protected_changes": broken,
            "pin_map": pin_map,
            "nc_changes": [p["pin"] for p in changed if None in (p["from"], p["to"])],
            "added": added,
            "removed": removed,
            "split": split,
            "merged": merged,
            "changed_count": len(changed) + len(added) + len(removed),
        },
        issues,
    )
