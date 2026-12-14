"""从发布契约选择引脚，手册仅提供允许的硬件资源。"""

import re

from m10 import digest

TARGETS = {
    "cortex_m0": ("thumb-freestanding-eabi", "cortex_m0"),
    "cortex_m4": ("thumb-freestanding-eabi", "cortex_m4"),
    "rv32imac": ("riscv32-freestanding-none", "generic_rv32+m+a+c"),
}
ROLES = {
    "GPIO": {"OUT", "IN"},
    "UART": {"TX", "RX"},
    "SPI": {"SCK", "MISO", "MOSI", "CS"},
    "I2C": {"SCL", "SDA"},
    "ADC": {"IN"},
}


def check(value, message):
    if not value:
        raise ValueError(message)


def ident(x):
    check(
        isinstance(x, str) and re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,47}", x),
        "非法标识符",
    )
    return x


def uint(x):
    check(type(x) is int and 0 < x <= 4294967295, "无效的正整数")
    return x


def allocate(options):
    # 回溯避免被第一个可选 DMA 通道锁死
    ordered = sorted(options, key=lambda k: len(options[k]))
    result = {}

    def assign(i):
        if i == len(ordered):
            return True
        key = ordered[i]
        for choice in options[key]:
            ident(choice)
            if choice not in result.values():
                result[key] = choice
                if assign(i + 1):
                    return True
                del result[key]
        return False

    check(assign(0), "DMA 或中断资源冲突")
    return result


def resolve(state, manifest):
    s = state["schematic"]
    h = s["handoff"]
    m = state["manual_review"]
    level = state["rigor_level"]
    light = level == "L1"
    check(
        level == h["rigor_level"]
        and level in ("L1", "L2", "L3")
        and s["data_kind"] == manifest["data_kind"] == m["data_kind"],
        "来源或级别不符",
    )
    check(
        s["review_ready"] is True
        and m["review_ready"] is True
        and not s.get("issues")
        and not m.get("issues")
        and s["erc"]["errors"] == 0
        and m["proposal_id"] == h["proposal_id"],
        "等待同版 M03/M04",
    )
    c = manifest.get("firmware_contract") or {}
    check(
        c.get("bsp") and c.get("compatibility") and c.get("version_readout"),
        "M11 缺 BSP 契约",
    )
    b = c["bsp"]
    check(
        b["schematic"] == s["fingerprint"]
        and {"hardware": manifest["version"], "firmware": b["firmware"]}
        in c["compatibility"],
        "契约与原理图或版本矩阵不符",
    )
    ref = b["ref"]
    code = h["part_codes"][ref]
    note = m["handoff"]["M04"][code]
    spec = note["mcu"]
    pins = h["pin_nets"][ref]
    lib = m["library_checks"][code]
    check(
        note["mpn"] == b["mpn"]
        and spec["package"] == h["packages"][ref]
        and spec["source"].strip()
        and spec["cpu"] in TARGETS,
        "型号、封装或手册依据不符",
    )
    check(
        lib["ok"] is True
        and all(p["ok"] is True for p in lib["pins"])
        and set(pins) == set(spec["pins"]) == {p["number"] for p in lib["pins"]},
        "手册 AF 或逐脚校验不完整",
    )
    selected = {}
    check(
        len({ident(p["pad"]) for p in spec["pins"].values()}) == len(pins), "焊盘名重复"
    )
    for p in spec["pins"].values():
        check(type(p["fixed"]) is bool and (p["fixed"] or p["af"]), "未提供完整 AF")
        for fn, af in p["af"].items():
            ident(fn)
            ident(af)

    def use(item, fn):
        n = item["pin"]
        check(
            n not in selected and pins[n] and pins[n] == item["net"],
            "引脚重复或网络不符",
        )
        pad = spec["pins"][n]
        check(fn in pad["af"], "引脚不支持 " + fn)
        selected[n] = {
            "function": fn,
            "af": ident(pad["af"][fn]),
            "net": pins[n],
            "pin": n,
            "pad": ident(pad["pad"]),
        }

    check(c["boot_pins"] and c["debug"], "启动和调试信息缺失")
    for item in c["boot_pins"]:
        use(item, "BOOT")
        check(item["level"] in ("0", "1"), "启动电平未知")
        selected[item["pin"]]["level"] = item["level"]
    for item in c["debug"]:
        use(item, ident(item["signal"]))
    hz = uint(b["clock_hz"])
    clocks = [
        clock
        for clock in spec["clocks"]
        if uint(clock["input_hz"]) * uint(clock["mul"]) == hz * uint(clock["div"])
        and clock["source"] == b["clock_source"]
    ]
    check(clocks, "手册中无可用时钟树")
    tree = clocks[0]
    ident(tree["source"])
    devices = {}
    choices = {"dma": {}, "irq": {}}
    for req in b["devices"]:
        name = ident(req["name"])
        kind = req["kind"]
        inst = ident(req["instance"])
        check(name not in devices and kind in ROLES, "外设重复或不支持")
        hw = spec["instances"][inst]
        check(
            hw["kind"] == kind and hz % uint(hw["bus_div"]) == 0,
            "外设类型或总线分频不符",
        )
        bus = hz // hw["bus_div"]
        rate = uint(req["rate"])
        check(rate <= min(uint(hw["max_rate"]), bus), "外设速率越界")
        roles = set(req["pins"])
        check(roles and roles <= ROLES[kind], "引脚角色不符")
        if kind == "SPI":
            check("SCK" in roles and roles & {"MISO", "MOSI"}, "SPI 缺时钟或数据")
        if kind == "I2C":
            check(roles == ROLES[kind], "I2C 信号不完整")
        signals = {}
        for role, item in req["pins"].items():
            use(item, inst + "_" + role)
            signals[role] = selected[item["pin"]]
        check(
            type(req.get("initial", 0)) is int and req.get("initial", 0) in (0, 1),
            "初值无效",
        )
        if kind == "GPIO" and "OUT" in roles:
            check("initial" in req, "缺 GPIO 初值")
        if not light:
            for resource, pool in choices.items():
                policy = req[resource]
                if policy is not None:
                    allowed = hw[resource]
                    check(policy == "auto" or policy in allowed, "指定资源不支持")
                    pool[name] = allowed if policy == "auto" else [policy]
        devices[name] = {
            "kind": kind,
            "instance": inst,
            "pins": signals,
            "bus_hz": bus,
            "rate": rate,
            "initial": req.get("initial", 0),
        }
    check(
        devices
        and all(
            not net or n in selected or spec["pins"][n]["fixed"] is True
            for n, net in pins.items()
        ),
        "存在未声明的已接功能脚",
    )
    check(
        len({d["instance"] for d in devices.values()}) == len(devices), "外设实例重复"
    )
    for k, opts in choices.items():
        for name, v in allocate(opts).items():
            devices[name][k] = v
    if light:
        check(
            any("OUT" in d["pins"] and d["kind"] == "GPIO" for d in devices.values()),
            "L1 需要点亮引脚",
        )
    rows = [
        {
            "pin": n,
            "net": pins[n],
            "pad": pad["pad"],
            "af": pad["af"],
            "selected": selected.get(n),
        }
        for n, pad in spec["pins"].items()
    ]
    return {
        "contract_id": digest(c),
        "hardware": manifest["version"],
        "firmware": b["firmware"],
        "mpn": b["mpn"],
        "cpu": spec["cpu"],
        "clock": dict(tree, hz=hz),
        "level": level,
        "devices": devices,
        "rows": rows,
        "source": spec["source"],
    }


def migration(old, new):
    if not old or new["level"] == "L1":
        return []
    changes = []

    def compare(key, a, b):
        if a != b:
            changes.append({"item": key, "before": a, "after": b})

    for field in ("mpn", "cpu", "clock"):
        compare(field, old[field], new[field])
    for name in sorted(set(old["devices"]) | set(new["devices"])):
        a, b = [model["devices"].get(name, {}) for model in (old, new)]
        for k in ("instance", "kind", "bus_hz", "rate", "initial", "dma", "irq"):
            compare(name + "." + k, a.get(k), b.get(k))
        for role in sorted(set(a.get("pins", {})) | set(b.get("pins", {}))):
            compare(
                name + "." + role,
                a.get("pins", {}).get(role),
                b.get("pins", {}).get(role),
            )
    for model in [old, new]:
        check("rows" in model, "旧版引脚表缺失")

    def fixed(model):
        used = {
            v["pin"] for dev in model["devices"].values() for v in dev["pins"].values()
        }
        return [
            r["selected"]
            for r in model["rows"]
            if r["selected"] and r["pin"] not in used
        ]

    compare("boot/debug", fixed(old), fixed(new))
    return changes
