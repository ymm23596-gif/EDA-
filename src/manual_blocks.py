"""Versioned reference fragments. A card can suggest a design but cannot authorize PCB writes."""

MOTOR = dict(
    revision="SLVSAR1E pp.3–4,7,10",
    source="https://www.ti.com/lit/ds/symlink/drv8833.pdf",
    package="DRV8833PWP / HTSSOP-16",
    pins="nSLEEP AOUT1 AISEN AOUT2 BOUT2 BISEN BOUT1 nFAULT BIN1 BIN2 VCP VM GND VINT AIN2 AIN1".split(),
    connections=[
        "VM 对地至少 10 µF 陶瓷电容",
        "VINT 对地 2.2 µF / 6.3 V",
        "VCP 到 VM 接 10 nF X7R，至少 16 V",
        "散热焊盘与 13 脚均接地",
    ],
    pitfalls=[
        "nSLEEP 内部下拉，需主动使能",
        "nFAULT 开漏，核对上拉电压",
        "不可把 PWP 的电流额定值套给 PW",
        "逐桥核对堵转、散热、容差与续流",
    ],
)
SINK = dict(
    revision="DS12499 Rev 8 pp.4–6",
    source="https://www.st.com/resource/en/datasheet/stusb4500.pdf",
    package="STUSB4500 / QFN-24",
    pins=(
        "CC1DB CC1 NC CC2 CC2DB RESET SCL SDA DISCH GND ATTACH ADDR0 ADDR1 "
        "POWER_OK3 GPIO VBUS_EN_SNK A_B_SIDE VBUS_VS_DISCH ALERT POWER_OK2 VREG_1V2 VSYS VREG_2V7 VDD"
    ).split(),
    connections=[
        "CC1→A5、CC2→B5，禁止合并",
        "21、23 脚各用典型 1 µF 去耦",
        "24、18 脚取插座侧 VBUS",
        "未使用 VSYS 时接地",
    ],
    pitfalls=[
        "未启用无电池模式时 CC1DB、CC2DB 接地，启用时分别接对应 CC",
        "16 脚是低有效开漏控制信号，不可直接带负载",
        "须核对 PDO、外部开关耐压、放电、ESD、线缆及协商失败时负载状态",
    ],
)


def select(kind, ma=None):
    if kind not in ("motor", "pd"):
        raise ValueError("手册积木未收录")
    base = MOTOR if kind == "motor" else SINK
    card = dict(
        base,
        pins=dict(enumerate(base["pins"], 1)),
        version=1,
        release=False,
        status="参考片段，未验证封装、整板或实物",
    )
    if ma is not None:
        if type(ma) is not int or not 0 < ma <= 15000:
            raise ValueError("电流必须为正整数 mA")
        if kind == "motor":
            if ma > 1500:
                raise ValueError("超过该 PWP 参考片段单桥电流范围，不得套用")
            # Nominal trip, not a guaranteed load rating.
            r = 200 / ma
            card.update(
                sense_ohm=round(r, 5),
                nominal_trip_mA=ma,
                trip_range_mA=[round(mv / r, 2) for mv in (160, 240)],
                equation="R = 200 mV / 目标斩波电流(mA)，容差和功耗另核",
            )
        else:
            card.update(
                requested_mA=ma, pending="需提供供电端及线缆额定值、PDO 和实际功率路径"
            )
    return card


def require_capacity(request_ma, rated_ma):
    if (
        any(type(v) is not int or v <= 0 for v in (request_ma, rated_ma))
        or request_ma > rated_ma
    ):
        raise ValueError(
            f"要求 {request_ma} mA，已核对器件上限 {rated_ma} mA，拒绝生成"
        )
