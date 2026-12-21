"""引脚复用分配与冲突定位。"""

from engineering import fields, ident, outcome, require, unique


def check(data):
    fields(data, "candidates reserved locked", "profiles")
    options = data["candidates"]
    locked = data["locked"]
    require(
        isinstance(options, dict)
        and 0 < len(options) <= 128
        and isinstance(locked, dict),
        "引脚表无效",
    )
    reserved = set(unique(data["reserved"])) if data["reserved"] != [] else set()
    choices = {ident(signal): unique(pins, 64) for signal, pins in options.items()}
    for signal, pin in locked.items():
        require(
            signal in choices and ident(pin) in choices[signal], "锁定脚不在手册候选项"
        )
    if "profiles" not in data:
        return allocate(choices, reserved, locked)
    profiles = data["profiles"]
    require(
        isinstance(profiles, dict) and 0 < len(profiles) <= 16,
        "需要 1 至 16 组复用方案",
    )
    keys = None
    attempts = {}
    best = None
    for name, bundle in sorted(profiles.items()):
        ident(name)
        require(
            isinstance(bundle, dict) and bundle and bundle.keys() <= choices.keys(),
            "复用方案信号不符",
        )
        if keys is None:
            keys = set(bundle)
        require(keys == bundle.keys(), "各组必须覆盖相同信号")
        for signal, pin in bundle.items():
            require(ident(pin) in choices[signal], "复用方案含未声明的引脚")
        if any(k in locked and locked[k] != p for k, p in bundle.items()):
            attempts[name] = ["与已锁定引脚冲突"]
            continue
        result = allocate(choices, reserved, locked | bundle)
        attempts[name] = result["issues"]
        if best is None and result["ok"]:
            best = {**result["values"], "selected_profile": name}
    values = best or {
        "mapping": {},
        "reserved": sorted(reserved),
        "selected_profile": None,
    }
    return outcome(
        {**values, "profiles": attempts}, [] if best else ["无完整可用的复用方案"]
    )


def allocate(choices, reserved, locked):
    owner = {}
    issues = []
    for signal, pin in sorted(locked.items()):
        if pin in reserved or pin in owner:
            issues.append(signal + " 锁定冲突 " + pin)
        else:
            owner[pin] = signal

    def assign(signal, seen):
        for pin in choices[signal]:
            if pin in reserved or pin in seen:
                continue
            seen.add(pin)
            old = owner.get(pin)
            if old is None or (old not in locked and assign(old, seen)):
                owner[pin] = signal
                return True
        return False

    conflicts = {}
    for signal in sorted(choices.keys() - locked.keys()):
        if not assign(signal, set()):
            conflicts[signal] = {pin: owner.get(pin, "保留") for pin in choices[signal]}
            issues.append(signal + " 无空闲候选脚 " + ",".join(choices[signal]))
    return outcome(
        {
            "mapping": {} if issues else {sig: p for p, sig in owner.items()},
            "reserved": sorted(reserved),
            "conflicts": conflicts,
        },
        issues,
    )
