# M03 · 硬件手册与 S11 追溯

| 资料 | 采用内容与复核点 |
|---|---|
| [ST DS5319](https://www.st.com/resource/en/datasheet/stm32f103c8.pdf) 表 5，第 28–33 页 | LQFP48，0.5 mm 脚距。5、6 脚接 HSE，7 复位，8/9 为模拟地和电源，44 为 BOOT0。见 [48 脚表](../../projects/STM32/C8T6-pins.csv)。 |
| [ST DS5792](https://www.st.com/resource/en/datasheet/stm32f103ze.pdf) 表 5，第 31–36 页 | LQFP144，0.5 mm 脚距。23、24 接 HSE，25 复位，30、31 接地，32、33 取模拟电源，106 必须 NC。见 [144 脚表](../../projects/STM32/ZET6-pins.csv)。 |
| [ST AN2586](https://www.st.com/resource/en/application_note/an2586-stm32-hardware-design-guidelines-stmicroelectronics.pdf) 第 7–17 页 | 各 VDD 配 100 nF，另配总储能。VBAT 无电池时接 VDD 加 100 nF。VDDA 滤波后就近配 1 µF 和 100 nF。VSSA 接完整地。晶体回路靠近 OSC 引脚。 |
| [Diodes AP7333](https://www.diodes.com/datasheet/download/AP7333.pdf) 第 1–4 页与应用说明 | 33SAG 版本 SOT23，1 输入 2 输出 3 地，输入 4.7 µF、输出 1 µF 陶瓷紧靠器件。以数据表试验条件 207 ℃/W 估计，0.195 W 温升约 40 ℃。实板散热和有效电容仍需复测。 |

两份 MCU 手册逐页提取，按表 5 对照库脚号、名称及焊盘，合并行单独复核。系统库引脚方向均显示 Undefined，保留原记录，以电气角色表和端点比对补查，不将此项签为通过。20 个库对象均核过符号和焊盘编号集合，Type-C 4 个外壳脚共用 7 号。保护件、开关和连接器按库规格快速核对，商城附件下载受限，采购前还需原图确认机械尺寸。

每路 CC 用独立 5.1 kΩ 下拉。8 MHz 晶体标称负载 8 pF，按杂散 3 pF 假设，两只 10 pF 串联等效 5 pF，起振裕量及频偏待测。PA13/14 分配给 SWD，PA9/10 为串口，BOOT0 默认低、按住时拉高，PB2 下拉。板载灯和按键引脚可复用，接外设需考虑板载负载。调试口不锁定。
