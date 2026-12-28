"""核验仅大小写变更。只接受同一 PCB 的官方 API 快照，不向编辑器写入。"""

from collections import Counter

from assembly_review import devices
from m18_facts import net_map
from native_checks import compound, name, records, require, signature


def _plan(groups):
    require(isinstance(groups, dict) and groups, "未声明需要核准的名称")
    targets = {}
    for target, variants in groups.items():
        name(target, "目标名")
        require(
            target.isascii()
            and target == target.strip()
            and isinstance(variants, list)
            and all(
                isinstance(s, str) and s.lower() == target.lower() and s.isascii()
                for s in variants
            )
            and target in variants
            and len(set(variants)) == len(variants) >= 2,
            "只允许显式列举同一名称的大小写写法",
        )
        require(target.lower() not in targets, "目标名重复")
        targets[target.lower()] = (target, set(variants))
    return targets


def _target(value, targets, after):
    if value is None or value == "":
        return value
    name(value, "网络")
    action = targets.get(value.lower())
    if not action:
        return value
    target, variants = action
    require(value in variants, "存在未声明的大小写写法")
    require(not after or value == target, "改名后仍存在旧网络名")
    return target


def _table(text, targets, after, schematic):
    parts = devices(text)
    pins = {}
    observed = {target: set() for target, _ in targets.values()}
    for ref, rows in net_map(text, strict=True).items():
        require(ref in parts, "端点没有器件")
        for pin, label in rows.items():
            target = _target(label, targets, after)
            pins[ref, pin] = target
            if target in observed:
                observed[target].add(label)
    require(all(observed.values()), "目标网络缺少端点")
    if schematic:
        require(
            all(len(values) == 1 for values in observed.values()),
            "原理图中存在可能被合并的独立网络",
        )
    return parts, pins


def _snapshot(source, targets, after):
    snapshots = {}
    registry = Counter()
    affected = Counter()
    changed = Counter()
    pads = Counter()
    original_names = set()

    def resolve(kind, label):
        target = _target(label, targets, after)
        if target and target.lower() in targets:
            affected[kind] += 1
            if label != target:
                original_names.add(target)
                changed[kind] += 1
            if kind == "PAD_NET":
                pads[target] += 1
            elif kind == "NET":
                registry[target] += 1
        return target

    for kind, uid, body in records(source):
        if kind == "DOCHEAD":
            require(not snapshots, "PCB 文档头重复")
            body = {
                k: v
                for k, v in body.items()
                if k not in ("client", "updateTime", "version")
            }
        elif kind == "NET":
            [network] = compound(uid, kind, 2)
            require(isinstance(network, str), "登记名称格式错误")
            uid = ("NET", resolve(kind, network))
        elif kind == "RULE_SELECTOR":
            [key] = compound(uid, kind, 2)
            if isinstance(key, list) and key[:1] == ["NET"]:
                require(len(key) == 2, "网络规则索引异常")
                require(isinstance(key[1], str), "规则网络格式错误")
                uid = ("NET", resolve(kind, key[1]))
        if kind == "PAD_NET":
            compound(uid, kind, 4)
            require("padNet" in body, "缺少焊盘网络字段")
            body["padNet"] = resolve(kind, body["padNet"])
        elif (
            kind in {"LINE", "VIA", "ARC", "FILL", "POUR", "PAD", "REGION", "POLYLINE"}
            and "netName" in body
        ):
            body["netName"] = resolve(kind, body["netName"])
        require((kind, uid) not in snapshots, "规范化导致网络或规则合并")
        snapshots[kind, uid] = signature(body)
    for target, _ in targets.values():
        require(after or target in original_names, "变更前缺少需要修正的 PCB 名称")
        require(
            registry[target] == 1 and pads[target] > 0,
            "网络表登记不唯一或没有实体焊盘映射",
        )
    return snapshots, affected, changed, pads


def audit_case_rename(before, after, groups):
    """每版提供 schematic / pcb 两份 Protel2 和 source 文档流。groups 按目标名列出允许的写法。"""
    targets = _plan(groups)

    def capture(data, edited):
        fields = ("schematic", "pcb", "source")
        require(
            isinstance(data, dict)
            and all(isinstance(data.get(k), str) for k in fields),
            "缺少同版原理图、PCB 网表或文档流",
        )
        a, pins = _table(data["schematic"], targets, edited, True)
        b, land_pins = _table(data["pcb"], targets, edited, False)
        require(pins == land_pins, "原理图与 PCB 逐脚结果不一致")
        return a, b, pins, _snapshot(data["source"], targets, edited)

    left, right = capture(before, False), capture(after, True)
    require(left[:2] == right[:2], "器件属性出现额外变化")
    require(left[2] == right[2], "引脚连接出现额外变化")
    a, scope, changes, pads = left[3]
    b, scope_after, _, pads_after = right[3]
    require(
        scope == scope_after and pads == pads_after and a == b,
        "PCB 身份、几何、规则或其他对象发生额外变化",
    )
    endpoints = Counter(left[2].values())
    require(
        all(pads[target] >= endpoints[target] for target in groups),
        "焊盘网络记录少于网络端点",
    )
    return {
        "records": len(a),
        "scope": dict(sorted(scope.items())),
        "changed": dict(sorted(changes.items())),
        "endpoints": {k: endpoints[k] for k in groups},
        "mapped_pads": dict(pads),
        "release": False,
        "limits": "仅比较已登记大小写差异及 PCB 文档记录。需独立复查原理图标记、已放焊盘、ERC、DRC 和飞线。",
    }
