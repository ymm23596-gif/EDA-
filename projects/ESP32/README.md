# ESP32-32E-DevKit · 文件协作评审样板

本机助手通过 request.json 接收需求，以 response.json 回传可复核记录。案例不使用额外模型 API。器件库检索需要专业版系统库，库存查询需访问供应商网站。不要把个人任务目录和本机令牌提交到公开仓库。

## 设计基线

- REQ-01 采用 ESP32-WROOM-32E-N4，板载天线朝外，模块接地焊盘 39 有九块实体焊盘。
- REQ-02 USB-C 仅供电。CC1、CC2 分别接 5.1 kΩ 下拉及 ESD 防护，输入串自恢复保险，AP2112K-3.3 稳压。设计目标为 65 × 40 mm 四层，1.6 mm，绿油白字。颜色属下单选项。
- REQ-03 两根 1×15 直插排针，间距 2.54 mm。IO34、35、36、39 仅作输入。电源和信号地共参考。
- REQ-04 J2 从脚 1 起依次为 GND、RXD0、TXD0、GND。外接 3.3 V 逻辑串口，收发交叉且共地。按住 BOOT，按下再松开 EN，再松开 BOOT 进入下载。保留调试能力，本次不烧录。
- REQ-05 IO18 高电平点亮红灯，串联 1 kΩ。IO0 和 EN 分别上拉，IO2、IO12 下拉。下载与复位时避免外设改变启动采样。
- REQ-06 原理图混合画法。原理图和 PCB 按同一份声明逐脚核对。实测、仿真和制造检查分别记录。

## 手册与边界

[乐鑫模组手册](https://documentation.espressif.com/esp32-wroom-32e_esp32-wroom-32ue_datasheet_en.pdf) 表 3、启动配置及外部电路给出引脚与参考电路。EN 采用 10 kΩ 和 1 µF，RC 时间常数约 10 ms。17–22、32 脚为 NC。去耦采用两颗 10 µF 及 100 nF，标称 20 µF 与手册图 9 的 22 µF 有差异。直流偏压下有效容量和无线发射压降待测。[乐鑫布局指南](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32/pcb-layout-design.html) 用于核对天线和底板关系。

[AP2112 数据手册](https://www.diodes.com/datasheet/download/AP2112.pdf) 的 SOT25 管脚为 VIN、GND、EN、NC、VOUT。输入输出各 4.7 µF。按 5.25 V 输入、3.3 V 输出、环境 40 ℃、184 ℃/W 估算，200 mA 平均总负载的损耗约 0.39 W、结温约 112 ℃，500 mA 连续负载会超限。暂限整板平均电流 200 mA，须实测温升、射频发射峰值和电源完整性。不得用稳压器额定电流推导排针对外供电能力。

[设计声明与引脚核对](../../src/esp32/design.py) · [脚号与实体焊盘](pins.csv) · [国内商城库存快照](stock.csv)。库存只标识查询时公开页面的数值，未核实 SMT 备料与替代件。样板供设计评审，不构成打板放行。
