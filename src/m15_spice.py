"""仅从数值构造降阶模型，禁止运行输入中的任意 SPICE 指令。"""

import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from m02 import ROOT


def discover():
    local = ROOT / ".local/m15/Spice64/bin/ngspice_con.exe"
    exe = (
        str(local)
        if local.is_file()
        else shutil.which("ngspice_con") or shutil.which("ngspice")
    )
    if not exe:
        return None
    info = subprocess.run([exe, "-v"], capture_output=True, timeout=10, check=True)
    version = re.search(rb"ngspice-[0-9.]+", info.stdout + info.stderr)
    if not version:
        raise ValueError("无法核实 ngspice 版本")
    return exe, version[0].decode()


def deck(v, step, r, c, esr, limit, gain, p1, p2):
    # 受限戴维南电源。基准负载折入稳态工作点，阶跃为增量。
    return f"""M15 incremental supply and independent loop
Vref ref 0 PWL(0 0 100u {v})
Breg 0 out I=min({limit},max(0,(v(ref)-v(out))/{r}))
Rleak out 0 1e8
Resr out cap {esr}
Cout cap 0 {c}
Iload out 0 PULSE(0 {step} 500u 10n 10n 5u 2m)
Vgate gate 0 PULSE(0 1 1m 10n 10n 50u 2m)
Sshort out 0 gate 0 fault
.model fault sw(Ron=0.001 Roff=1e10 Vt=0.5 Vh=0.1)
Vin in 0 DC 0 AC 1
Eg a 0 in 0 {gain}
R1 a b 1
C1 b 0 {1 / (2 * math.pi * p1)}
Ebuf d 0 b 0 1
R2 d loop 1
C2 loop 0 {1 / (2 * math.pi * p2)}
.control
set wr_singlescale
save all @breg[i]
tran 0.5u 1.5m
wrdata tran.txt v(out) @breg[i]
ac dec 100 0.01 1e10
wrdata ac.txt v(loop)
quit
.endc
.end
"""


def simulate(tool, netlist):
    base = ROOT / ".local"
    base.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=base) as tmp:
        directory = Path(tmp)
        (directory / "run.cir").write_text(netlist, encoding="ascii")
        proc = subprocess.run(
            [tool[0], "-n", "-b", "run.cir"],
            cwd=tmp,
            capture_output=True,
            timeout=25,
            check=False,
            env={
                **os.environ,
                "TEMP": tmp,
                "TMP": tmp,
                "HOME": tmp,
                "OMP_NUM_THREADS": "1",
            },
        )
        log = (proc.stdout + proc.stderr).decode(errors="replace")
        if proc.returncode or re.search(
            r"error:|aborted|timestep too small", log, re.IGNORECASE
        ):
            raise ValueError("ngspice 未收敛或运行失败 " + log[-350:])

        def values(name):
            rows = [
                tuple(map(float, line.split()))
                for line in (directory / name).read_text().splitlines()
            ]
            if not rows or any(
                len(row) != 3 or not all(map(math.isfinite, row)) for row in rows
            ):
                raise ValueError("仿真数据缺失或非有限")
            return rows

        wave = values("tran.txt")
        ac = values("ac.txt")
    if wave[-1][0] < 0.001499:
        raise ValueError("瞬态未完成")
    prev = None
    for f, x, y in ac:
        m = math.hypot(x, y)
        if prev and prev[0] >= 1 > m:
            t = math.log(prev[0]) / math.log(prev[0] / m)
            phase = prev[1] + t * (math.degrees(math.atan2(y, x)) - prev[1])
            break
        prev = m, math.degrees(math.atan2(y, x))
    else:
        raise ValueError("未找到环路交越点")

    def window(start, end):
        return [(t * 1e6, v, i) for t, v, i in wave if start <= t * 1e6 < end]

    nominal = window(490, 500)[-1][1]
    recovery = next(
        (t - 505 for t, v, _ in window(505, 999) if v >= nominal * 0.999), 494
    )
    return {
        "tool": tool[1],
        "phase_deg": round(180 + phase, 4),
        "recovery_us": round(recovery, 3),
        "startup_v": nominal,
        "drop_mv": round(1000 * (nominal - min(v for _, v, _ in window(500, 700))), 5),
        "short_a": max(abs(i) for _, _, i in window(1001, 1049)),
        "short_v": max(v for _, v, _ in window(1040, 1049)),
        "restart_v": wave[-1][1],
        "transient_points": len(wave),
        "ac_points": len(ac),
    }
