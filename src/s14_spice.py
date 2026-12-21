"""只用整数别名和已验证数字建立直流工作点，拒绝外部网表指令。"""

import math
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from dc_sim import number
from m02 import ROOT
from m10 import digest


def cross_check(tool, pins, plan, opened, expected):
    names = sorted(expected)
    aliases = {k: f"n{i}" for i, k in enumerate(names, 1)}
    lines = ["S14 linear network"]
    for i, (net, value) in enumerate(sorted(plan["fixed_v"].items()), 1):
        lines.append(f"V{i} {aliases[net]} 0 {number(value):.17g}")
    for i, (ref, spec) in enumerate(sorted(plan["resistors"].items()), 1):
        if ref not in opened:
            a, b = (aliases[net] for net in pins[ref].values())
            lines.append(f"R{i} {a} {b} {number(spec['ohm']):.17g}")
    lines.extend(
        [
            ".control",
            "set numdgt=15",
            "set wr_singlescale",
            "op",
            "wrdata dc.txt " + " ".join(f"v({aliases[k]})" for k in names),
            "quit",
            ".endc",
            ".end",
        ]
    )
    deck = "\n".join(lines) + "\n"
    base = ROOT / ".local"
    base.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=base) as folder:
        location = Path(folder)
        (location / "dc.cir").write_text(deck, encoding="ascii")
        proc = subprocess.run(
            [tool[0], "-n", "-b", "dc.cir"],
            check=False,
            capture_output=True,
            timeout=15,
            cwd=folder,
            env={
                **os.environ,
                "HOME": folder,
                "TEMP": folder,
                "TMP": folder,
                "OMP_NUM_THREADS": "1",
            },
        )
        log = (proc.stdout + proc.stderr).lower()
        if proc.returncode or any(
            term in log
            for term in (b"error:", b"singular matrix", b"aborted", b"failed")
        ):
            raise ValueError("ngspice 直流求解失败")
        values = list(map(float, (location / "dc.txt").read_text("ascii").split()))
    if len(values) != 1 + len(names) or not all(map(math.isfinite, values)):
        raise ValueError("ngspice 直流工作点数据异常")
    volts = dict(zip(names, values[1:], strict=True))
    diff = {k: abs(expected[k] - volts[k]) for k in names}
    return {
        "tool": tool[1],
        "deck_id": digest(deck),
        "volts": volts,
        "max_error_v": max(diff.values()),
        "mismatches": [
            k
            for k in names
            if not math.isclose(expected[k], volts[k], abs_tol=1e-6, rel_tol=1e-6)
        ],
    }
