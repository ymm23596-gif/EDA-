"""M04/M09 逐页核对已连引脚、NC、原理图和 PCB 网表及全部实物焊盘。

输入使用同一工程的两份 Protel2、图页 UUID 清单、逐页 source 和 rows，
以及与 footprint_review 相同的 placements。支持跨页多单元和同号多焊盘。
rows 每行是 [位号, 图元 ID, Unique ID, 引脚行]，每个引脚行依次为
编号、名称、noConnected、X、Y、引脚图元 ID、类型。空脚也须回读。
可选 single_reads 每行依次为图页 UUID、位号、脚号、引脚图元 ID、单脚接口读到的 noConnected。
"""

from collections import Counter, defaultdict

from assembly_review import devices
from m18_facts import net_map
from native_checks import name, number, require
from sheet_move_review import sheet


def _rows(value, size):
    require(
        isinstance(value, list)
        and all(isinstance(row, (list, tuple)) and len(row) == size for row in value),
        "回读行格式损坏",
    )
    return value


def _schematic(manifest, snapshots, parts):
    require(
        isinstance(manifest, list) and manifest and isinstance(snapshots, list),
        "缺少图页清单或回读",
    )
    expected = {name(u, "图页 UUID") for u in manifest}
    require(len(expected) == len(manifest), "重复图页")
    seen = set()
    refs = set()
    pins = {}
    count = 0
    for data in snapshots:
        require(isinstance(data, dict), "缺少回读内容")
        pg, rows = sheet(name(data.get("source"), "图页源数据"))
        require(pg in expected and pg not in seen, "图页重复或非目标图页")
        seen.add(pg)
        target = {}
        nc = set()
        explicit = set()
        for k, r in rows.values():
            if k != "ATTR":
                continue
            owner = r.get("parentId")
            if r.get("key") == "Designator" and r.get("value") in parts:
                require(
                    owner in rows
                    and rows[owner][0] == "COMPONENT"
                    and owner not in target,
                    "位号父图元缺失或重复",
                )
                target[owner] = r["value"]
            if (
                r.get("key") == "NO_CONNECT"
                and isinstance(owner, str)
                and "-" in owner
                and owner not in rows
            ):
                require(
                    owner not in explicit and r.get("value") in ("yes", "no"),
                    "不连接标记重复或无效",
                )
                explicit.add(owner)
                if r["value"] == "yes":
                    nc.add(owner)
        visited = set()
        actual = set()
        for ref, owner, uid, group in _rows(data.get("rows"), 4):
            name(ref, "位号")
            require(
                name(owner, "器件 ID") not in visited and target.get(owner) == ref,
                "图页器件重复或串页",
            )
            visited.add(owner)
            refs.add(ref)
            require(
                parts[ref].get("Unique ID") == name(uid, "唯一标识"), "回读器件身份不符"
            )
            count += 1
            for n, label, mark, x, y, key, kind in _rows(group, 7):
                endpoint = (ref, name(n, "引脚编号"))
                require(
                    name(key, "引脚 ID").startswith(owner + "-")
                    and endpoint not in pins
                    and key not in actual,
                    "引脚重复或跨器件",
                )
                actual.add(key)
                require(
                    isinstance(label, str)
                    and isinstance(kind, str)
                    and type(mark) is bool
                    and mark == (key in nc),
                    "NC 标记与引脚回读不符或记录损坏",
                )
                pins[endpoint] = (pg, mark, label, number(x, "X"), number(y, "Y"), key)
        require(
            visited == target.keys() and explicit <= actual, "图页漏读器件或 NC 孤立"
        )
    require(
        seen == expected and refs == parts.keys() and pins, "图页、位号或引脚回读不全"
    )
    return pins, count


def _lands(placements, parts):
    groups = defaultdict(list)
    seen = set()
    refs = set()
    for ref, lib, uid, x, y, layer, angle, pads in _rows(placements, 8):
        name(lib, "封装 ID")
        name(uid, "PCB 器件 ID")
        require(name(ref, "位号") in parts and ref not in refs, "重复或未知的 PCB 位号")
        refs.add(ref)
        for row in _rows(pads, 12):
            n, net = row[:2]
            key = name(row[7], "焊盘图元")
            require(
                key not in seen and isinstance(net, str) and net == net.strip(),
                "焊盘重复或网络字段损坏",
            )
            seen.add(key)
            groups[ref, name(n, "焊盘编号")].append((key, net))
    require(refs == parts.keys(), "PCB 器件回读不完整")
    return groups


def audit_pin_inventory(
    schematic,
    pcb,
    manifest,
    snapshots,
    placements,
    *,
    no_pins=None,
    include_details=False,
    single_reads=None,
):
    """按位号和脚号核对。无引脚的机械件需逐项列明原因。网络名大小写差异不得自动消除。"""
    left, right = devices(schematic), devices(pcb)
    require(left.keys() == right.keys(), "两端位号集合不完整")
    identities = set()
    for ref, row in left.items():
        uid = name(row.get("Unique ID"), "器件唯一标识")
        require(
            uid not in identities
            and uid == right[ref].get("Unique ID")
            and name(row.get("FOOTPRINT"), "封装") == right[ref].get("FOOTPRINT"),
            "两端身份或封装不一致",
        )
        identities.add(uid)
    a, b = (net_map(v, strict=True) for v in (schematic, pcb))
    pins, units = _schematic(manifest, snapshots, left)
    pads = _lands(placements, left)
    exempt = left.keys() - {r for r, n in pins}
    reasons = {} if no_pins is None else no_pins
    require(
        isinstance(reasons, dict)
        and reasons.keys() == exempt
        and all(isinstance(s, str) and s.strip() for s in reasons.values()),
        "无脚器件清单缺失或不准确",
    )
    require(pins.keys() == pads.keys(), "符号与物理焊盘编号集合不一致")
    for netlist in (a, b):
        require(
            all((r, n) in pins for r, v in netlist.items() for n in v),
            "网表包含未回读端点",
        )
    singles = {}
    for page, ref, number_, key, value in _rows(
        [] if single_reads is None else single_reads, 5
    ):
        endpoint = name(ref, "抽查位号"), name(number_, "抽查脚号")
        require(endpoint in pins and endpoint not in singles, "抽查引脚未知或重复")
        require(
            (page, key) == (pins[endpoint][0], pins[endpoint][5])
            and type(value) is bool,
            "单脚抽查串页、图元不符或结果异常",
        )
        singles[endpoint] = value
    findings = []
    details = []
    order = {page: idx for idx, page in enumerate(manifest, 1)}
    for (ref, n), (pg, mark, label, x, y, key) in sorted(pins.items()):
        p = a.get(ref, {}).get(n, "")
        q = b.get(ref, {}).get(n, "")
        errors = []
        if singles.get((ref, n), mark) != mark:
            errors.append("单脚接口与器件引脚的 NC 状态不一致，需复核")
        if not p and not mark:
            errors.append("悬空未标 NC")
        if mark and (p or q):
            errors.append("NC 脚带网络")
        if p != q:
            errors.append(
                "仅大小写不同" if p.casefold() == q.casefold() else "双端网络不一致"
            )
        wrong = [key for key, net in pads[ref, n] if net != q]
        if wrong:
            errors.append("焊盘网络不一致")
        if include_details:
            details.append(
                [order[pg], ref, n, label, mark, p, q, x, y, len(pads[ref, n]), errors]
            )
        if errors:
            findings.append(
                {
                    "ref": ref,
                    "pin": n,
                    "label": label,
                    "page": pg,
                    "xy": [x, y],
                    "noConnected": mark,
                    "schematic": p,
                    "pcb": q,
                    "wrong_pads": wrong,
                    "issues": errors,
                    **(
                        {"single_noConnected": singles[ref, n], "primitive": key}
                        if (ref, n) in singles
                        else {}
                    ),
                }
            )
    return {
        **(
            {"details": details, "manifest": manifest.copy()} if include_details else {}
        ),
        **({"single_reads": len(singles)} if single_reads is not None else {}),
        "pages": len(manifest),
        "refs": len(left),
        "units": units,
        "pins": len(pins),
        "connected": sum(map(len, a.values())),
        "nc": sum(row[1] for row in pins.values()),
        "pads": sum(map(len, pads.values())),
        "shared_numbers": sum(len(g) > 1 for g in pads.values()),
        "no_pins": reasons,
        "pending": len(findings),
        "counts": dict(Counter(v for r in findings for v in r["issues"])),
        "findings": findings,
        "release": False,
    }
