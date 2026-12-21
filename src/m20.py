"""引脚复用分配与冲突定位。"""

from engineering import fields, ident, outcome, require, unique


def check(data):
    fields(data, "candidates reserved locked")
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
    owner = {}
    issues = []
    for signal, pin in sorted(locked.items()):
        require(
            signal in choices and ident(pin) in choices[signal], "锁定脚不在手册候选项"
        )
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

    for signal in sorted(choices.keys() - locked.keys()):
        if not assign(signal, set()):
            issues.append(signal + " 无空闲候选脚 " + ",".join(choices[signal]))
    return outcome(
        {"mapping": {sig: p for p, sig in owner.items()}, "reserved": sorted(reserved)},
        issues,
    )
