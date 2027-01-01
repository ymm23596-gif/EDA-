# EDA 智绘大师

## 本地桌面客户端 + AI Agent + 开源工具集

**已有本地安装**可双击 `EDA-Studio.exe`。**从源码首次运行**请先安装带 Tk 的 64 位 Python 3.11+。Windows x64 上双击 [Setup-Studio.cmd](Setup-Studio.cmd)，首次从微软 NuGet 下载并校验 WebView2 SDK，在项目内构建新版窗口。之后双击 [Start-EDA.cmd](Start-EDA.cmd) 即可离线打开。未准备新版组件时保留经典窗口。无需域名或自建服务器。

在新版首页点「网表比对 → 开始比对」，查看示例中 R1 第 2 脚的网名差异。也可点「浏览样板」放大查看两块 STM32 的 PCB 和原理图。按 `Ctrl + K` 搜索工具、模块或操作。这些步骤无需模型密钥，也不会改动工程。

| 使用方式 | 从哪里开始 | 模型调用 |
| --- | --- | --- |
| 已有 AI 助手，有本地执行权限 | 让它打开仓库，粘贴「设计任务 → 复制接入说明」 | 使用该助手的会话及额度，项目不另发 API 请求 |
| 用文件交接多轮任务 | 「文件协作 → 看 ESP32 实例 → 用此需求起草」，修改后生成任务文件 | 助手在本机读写任务文件，工作台无需模型 API Key |
| 普通聊天窗口 | 「复制提问」发给助手，将 JSON 回传到「本地核对」 | 自行决定发送的脱敏内容 |
| 桌面直连 | 「模型接入」选择平台、模型 ID 或本机 Ollama | 核对目标和请求后逐次发送，外部 API 可能计费 |

各入口共用同一套规则与本地工具。「工程操作」可检查公开样板副本、重画 STM32 样板原理图接线或继续满足前置条件的 M14 工程。「工具与规范」可查 100 项组成，40 项工作台工具附可运行示例。详见[安装和接入指南](docs/桌面工作台.md)。

### 实例 · 免 API Key 文件协作画 ESP32

[原生工程与两页原理图](projects/ESP32/README.md) · [PCB 预览](projects/ESP32/PCB.png) · [关闭重开后的核对数据](projects/ESP32/verification.json)

本机助手接收需求，用嘉立创 EDA 专业版在独立工程内完成布板，再回传检查记录。A01 为 65 × 40 mm 四层评审板。请保留整个工程目录，实物功能和制造条件仍需验证。

面向使用嘉立创 EDA 专业版的硬件开发者。项目目标是把需求确认、原理图与 PCB 设计、工程读回检查和交付串成可复查的工作流程。开发者可以选择工程执行或边教边做模式，并在换会话时从上次交接处继续。

[完整提示词版本目录](docs/EDA%20%E6%99%BA%E7%BB%98%E5%A4%A7%E5%B8%88%20%C2%B7%20%E5%AE%8C%E6%95%B4%E6%8F%90%E7%A4%BA%E8%AF%8D/README.md) · [下载最终版 v2.3.2（Word）](docs/EDA%20%E6%99%BA%E7%BB%98%E5%A4%A7%E5%B8%88%20%C2%B7%20%E5%AE%8C%E6%95%B4%E6%8F%90%E7%A4%BA%E8%AF%8D/%E6%9C%80%E7%BB%88%E7%89%88-EDA%20%E6%99%BA%E7%BB%98%E5%A4%A7%E5%B8%88%20%C2%B7%20%E5%AE%8C%E6%95%B4%E6%8F%90%E7%A4%BA%E8%AF%8D%20v2.3.2.docx)

[观看 60 秒宣传片](https://raw.githubusercontent.com/ymm23596-gif/EDA-/main/docs/%E5%AE%A3%E4%BC%A0%E7%89%87/EDA-Promo.mp4) · [项目与赛事介绍](docs/宣传片/README.md)

<a name="taishan4m-status"></a>

## 大型工程复核 · 泰山派 4M

> **复刻暂停，整板尚未完成。** 受时间和经费限制，立创·泰山派 4M（RK3588）开发板复刻停在 ECO-10 本地评审版。此次仅暂停这个案例，EDA 智绘大师将继续迭代。

我们选用[立创开发板发布的开源工程](https://oshwhub.com/li-chuang-kai-fa-ban/project_milnigbx)，目的是在复杂的多页原理图和多层 PCB 上检验 EDA 智绘大师。我们在独立副本上测试了工程导入与重开、图板一致性检查、局部修改、问题定位和改后复查，并把遇到的问题转成可重复运行的软件测试。这个案例没有验证工具能从零独立设计同等复杂度的主板。

| 截至暂停时 | 进度与验证范围 |
| --- | --- |
| 已完成的工程工作 | 在嘉立创 EDA 专业版中重新打开并核对 42 页原理图、12 层 PCB 和 1,497 个位号，完成多轮图面整理、局部修正与回读。 |
| 已完成的规则检查 | 原理图 ERC 为 0 错误，仍有 9 组警告。PCB DRC 为 0 错误，飞线为 0。 |
| 仍待核实 | 内存供电和启动时序、高速信号与回流路径、封装及装配工艺。 |
| 尚未完成 | 信号完整性和电源完整性验证、板厂可制造性复核、实物打样、上电及整板功能测试。 |

截至暂停时，通用工具通过了 160 项软件回归测试。各项测试的覆盖范围见下方记录。**这些结果不能证明整板可正常启动或与原板功能等同，当前版本仅供学习和评审，不能据此直接投板或量产。**

[原生复核与问题定位](docs/报告/Taishan4M/README.md) · [100 项联查导航](docs/报告/Taishan4M/全体系导航.html)

[案例 122 · 大工程延迟加载、网名分组与布线别名](tests/case-122-large-board/run.py)

[案例 123 · 多页预览空白、重复与重取保护](tests/case-123-preview-recovery/run.py)

[案例 124 · 超长文档回读、标识校验与临时目录清理](tests/case-124-large-source/run.py)

[案例 125 · 同名异拼与实际铜区接触分开核对](tests/case-125-copper-contact/run.py)

[案例 126 · 原理图平移后独立检查线段和遗留网络标签](tests/case-126-sheet-move/run.py)

[案例 127 · 差分对双源长度核对与缺证据拦截](tests/case-127-pair-screen/run.py)

[案例 128 · 大型中文网表的无损传输与回执校验](tests/case-128-net-utf8/run.py)

[案例 129 · 栅格整理必须保留真实引脚接触与分支](tests/case-129-grid-contact/run.py)

[案例 130 · 拦截图板一致但供货封装不一致的器件](tests/case-130-assembly-review/run.py)

[案例 131 · 局部改版与重铺覆铜复核](tests/case-131-eco-scope/run.py)

[案例 132 · 反馈分压与不装位复核](tests/case-132-feedback-review/run.py)

[案例 133 · 手册额定值与双端改动范围](tests/case-133-rating-review/run.py)

[案例 134 · 串阻两侧差分路径联查](tests/case-134-series-pair/run.py)

[案例 135 · 按实际覆铜和热焊盘辐条复查参考层](tests/case-135-plane-projection/run.py)

[案例 136 · 核对工程库、放置焊盘与封装内过孔](tests/case-136-footprint-review/run.py)

[案例 137 · 手册供电模式与 NC 交叉检查](tests/case-137-supply-pins/run.py)

[案例 138 · 跨页复核可见属性位置与内容](tests/case-138-schematic-labels/run.py)

[案例 139 · 全页引脚、空脚与实体焊盘核对](tests/case-139-pin-inventory/run.py)

[案例 140 · 原理图文字遮挡与导线相交筛查](tests/case-140-label-clearance/run.py)

[案例 141 · 离线引脚表检索与差异定位](tests/case-141-pin-explorer/run.py)

[案例 142 · 网络改名的端点、覆铜与规则复核](tests/case-142-net-case-review/run.py)

[案例 143 · 重建覆铜后的逐轮廓校验](tests/case-143-pour-regression/run.py)

[案例 144 · 单脚 NC 接口与整件读回交叉检查](tests/case-144-pin-readback/run.py)

[案例 145 · ECO 区分 NC、已连接和缺脚](tests/case-145-eco-nc-snapshots/run.py)

[案例 146 · 原理图矢量笔画重合复核](tests/case-146-symbol-strokes/run.py)

[案例 147 · 独立保存对照与线端复核](tests/case-147-coordinate-review/run.py)

[案例 148 · 原理图离线看图与跨版定位](tests/case-148-sheet-atlas/run.py)

[案例 149 · 带圆形标记的符号边界核对](tests/case-149-symbol-envelope/run.py)

[案例 150 · 独立副本复开差异复核](tests/case-150-reopen-review/run.py)

[案例 151 · 复开前后矢量图逐节点比对](tests/case-151-preview-reopen/run.py)

[案例 152 · 说明圈、器件笔画和圈外标注间隙](tests/case-152-annotation-clearance/run.py)

[离线原理图看图与检索](docs/离线原理图看图.md)　支持从本地快照生成单文件 HTML，按精确网名追踪端点。

[案例 153 · 一条命令复核离线原理图快照并对照版本](tests/case-153-atlas-cli/run.py)

[封装实放尺寸与孔读数复核](docs/焊盘复核.md)　保留制造待核项、原始读数与对照试验。

[案例 154 · 多边形焊盘孔读数的独立对照与回滚验证](tests/case-154-pad-hole-review/run.py)

[案例 155 · 实放贴片焊盘与直排方针的图纸尺寸复核](tests/case-155-land-review/run.py)

[过孔、焊盘与钢网开口复核](docs/过孔与钢网.md)　用同版实放回执、PCB 文档和工程库核对孔口、铜环、镜像、重叠开口与多层长槽。只读，保留制造待核项。

[案例 156 · 双面钻孔投影与口径边界](tests/case-156-via-stencil/run.py)　[案例 157 · 同号长槽和封装内过孔](tests/case-157-through-aperture/run.py)

[同网铜箔接触与差分复核](docs/同网铜箔复核.md)　核对真实线宽、镀孔、实放焊盘与覆铜，分列中心线端点、同网接触、换层跨度和线段总长差。可交叉核对编辑器逐段读数。

[案例 158 · 钻孔与跨层接触](tests/case-158-route-contact/run.py)　[案例 159 · 线长未变的断线与纯铜面网络](tests/case-159-trace-review/run.py)

[案例 160 · 逐段投影相邻参考面](tests/case-160-reference-paths/run.py)　区分端点附近的避让、双面参考空缺和额外地线覆盖，可追到每段的坐标与邻近通孔。

## v0.20.0 · 全流程复核

[全体系导航](docs/报告/v0.20.0/全体系导航.html) · [升级说明与验证记录](docs/报告/v0.20.0/README.md) · [项目限值复核](docs/报告/v0.20.0/项目限值复核.html) · [逐行对照示例](docs/报告/v0.20.0/工作台逐行对照.html)

下载仓库后双击导航页，按名称、编号或参数搜索，勾选任意组合即可生成去重的测试计划。也可在仓库根目录运行 `python -B src/checkup.py --plan --parts M04 S10`。导航页只生成命令，不会修改图纸。

[案例 115 · 100 项组成与定向联查](tests/case-115-component-scope/run.py)

[案例 116 · 选型数量、研读范围和去耦逐颗核对](tests/case-116-handoff-evidence/run.py)

[案例 117 · PCB 交接、分级审查与发布证据复核](tests/case-117-release-scope/run.py)

[案例 118 · S1–S14 专项识别与证据更新](tests/case-118-special-chain/run.py)

[案例 119 · 24 项工程复核的项目限值与改版对照](tests/case-119-engineering-limits/run.py)

[案例 120 · 89 项结果逐行核对与复核标记追踪](tests/case-120-bench-rows/run.py)

[案例 121 · 离线导航与定向测试计划一致性](tests/case-121-component-page/run.py)

## v0.19.0 · 工作台深度复核

[打开离线对照示例](docs/报告/v0.19.0/工作台版本对照.html) · [使用说明与 12 项增强参数](docs/工作台版本对照.md) · [对照案例](tests/case-114-bench-compare/实际输出/结果.json)

命令行、MCP 和离线页按同一子项编号对照两版结果，单列本次未运行的检查。可在离线页组合筛选变化项和待复核行，展开查看上版明细。既有 100 项组成保持不变。

- [G19–G22 电平预留、工艺偏差、并联反算与按键保护码](tests/case-111-electric-plus/input.json)　固定压降耗尽预算时不给出虚假的加宽倍数，电容并联数按总跌落反算。

- [G23–G26 多窗口突发、整块空间、禁布区与精确选排](tests/case-112-planning-plus/input.json)　同一份预算下，贪心选排覆盖五项，精确选排覆盖六项。

- [T17–T20 最坏偏差、周期同步、放大器误差与附加时延](tests/case-113-quick-plus/input.json)　电阻按容差边界选配，分流读数跨零时标明方向不定，差分时差计入连接器等附加时延。

## v0.18.0 · 100 项组成，26 个工具组与 14 个独立工具

[离线工作台示例](docs/报告/v0.18.0/工程工作台.html) · [新版使用指南](docs/工作台扩展.md) · [组成清单](docs/报告/v0.18.0/目录.json) · [完整输入](tests/case-110-century/input.json) · [案例验收](docs/验收表.md)

本轮新增 G19–G26 与 T17–T20。组成清单沿用上版计数方式，包含 1 个主控、28 个流程模块、28 个专项包、26 个工具组、14 个独立工具以及命令行、模型接入、离线报告三个共享入口。

在仓库根目录执行 `python -B -X utf8 src/workbench.py tests/case-110-century/input.json --only G24.conflicts T20`，查看分区共用擦除块和差分对内时差。下载 HTML 后可在本机选择分组或独立工具，按编号搜索、筛选待复核行、打印全部数据。所有样例使用合成输入。

- [G19–G22 电平、走线压降、储能与按键码窗](tests/case-107-electric/input.json)　示例回路压降 100 mV，K2 与 K3 码窗重叠。

- [G23–G26 总线突发、分区、装配干涉与测试选排](tests/case-108-planning/input.json)　平均负载在预算内，突发窗口超限。相邻分区没有重叠字节，仍共享一个擦除块。

- [T17–T20 阻值匹配、双时钟漂移、分流测流与差分时差](tests/case-109-quick/input.json)　示例双时钟在 60 秒达到 3 ms 漂移上限。正负电流分别计算容差边界。

## v0.17.0 · 工作台增强

[打开工作台复核示例](docs/报告/v0.17.0/工作台复核.html) · [增强参数与计算边界](docs/工作台增强.md) · [下载示例输入](tests/case-106-bench-review/input.json)

18 个工具组和 10 个独立工具保留旧编号。离线网页可筛选待复核记录，在仓库根目录执行 `python -B -X utf8 src/workbench.py tests/case-106-bench-review/input.json --attention` 获取相同记录的 JSON。示例采用合成数据，45 条标记按行计数。

- [G01–G03 备件、停用端点与累计漂移](tests/case-101-bench-core/input.json)　每套增加一件备件后只能配两套，停用跨接后路径消失。以首轮为基准可复核累计漂移。

- [G04–G08 容差边界、整帧峰值与偏移编码](tests/case-102-signal-plus/input.json)　采集样例增加帧头和启动暂停后峰值需求为 41206 B。

- [G09–G13 滞回识别、本体边距、混排、孔距与针序](tests/case-103-spatial-plus/input.json)　混排示例从六块增加至七块，器件中心在板内仍可检出外形越界。

- [G14–G18 受限地址、余料、料盘隔离、工时与缺陷优先级](tests/case-104-factory-plus/input.json)　样例复用两段旧料后只需一根新料，禁用站位的旧盘不再参与复用。

- [T10–T16 标识容差、位号排除、网格、补码与报文切片](tests/case-105-single-plus/input.json)　负半格向外对齐，三位补码 101 解析为 −3，越界读取被拒绝。

## v0.16.0 · 18 个工具组、10 个独立工具

[下载离线工作台示例](docs/报告/v0.16.0/工程工作台.html) · [工具目录与输入规则](docs/工具目录.md) · [完整输入](tests/case-100-catalog/input.json) · [验收记录](docs/验收表.md)

本版在原 66 项上增加 15 个工具组及 7 个独立工具。按新目录统计，主控 1、流程模块 28、专项包 28、工具组 18、独立工具 10 加上命令行、模型接入与离线报告 3 个已有入口，合计 88 项。原有 T01–T09 仍可单独调用。

用 `python -B -X utf8 src/workbench.py --catalog` 查看清单。在仓库根目录用 `python -B -X utf8 src/workbench.py tests/case-100-catalog/input.json --only G05.low T13` 查看低通频响和长度换算。以下样例均使用合成数据。

- [G04–G08 电阻选配、频响、采集、ADC 与标定](tests/case-96-signal/input.json)　低通在截止点的幅值比约 0.707，样例缓冲区 4 秒填满，标定外推有标识。

- [G09–G13 波形、坐标、拼板、孔距与针序](tests/case-97-spatial/input.json)　比较两种拼板方向后可排 9 块，孔距不足一处，连接器逆序差异为零。

- [G14–G18 总线地址、线材下料、贴片换料、工位排程与缺陷统计](tests/case-98-factory/input.json)　线材示例分配两根原料，余 6 mm。测试工位超预算 1 秒，同板重复事件可追踪。

- [T10–T16 标识、位号、长度、位域、字节序与增益换算](tests/case-99-single/input.json)　4K7 解析为 4700 Ω，104 为 100 nF，100 mil 为 2.54 mm，重叠位域会被拒绝。

## v0.15.0 · 66 个组成部分

1 个主控 + 28 个流程模块 + 28 个专项包 + 9 个独立工具。T01–T09 无需启动 EDA 或连接模型，单独运行不会改变工程、流程进度或验收状态。

[离线报告示例](docs/报告/v0.15.0/独立工具示例.html) · [使用指南及字段说明](docs/独立工具.md) · [三组合成样例](tests/case-95-workbench/input.json)

在仓库根目录运行 `python -B -X utf8 src/workbench.py tests/case-95-workbench/input.json` 查看三组结果。报告示例下载后用浏览器打开，支持按组查看、搜索和打印全部记录。

用 `python -B -X utf8 src/workbench.py tests/case-92-supply/input.json` 查看合成结果。加 `--only T02` 可单独计算库存齐套数。

### [T01 T02 T03](tests/case-92-supply/input.json) · 多板合单、库存齐套与包装补料

合并主板和两块灯板后，每套用 C01 五件、C02 一件。库存可配三套，目标六套时 C01 缺十三件，按包装补二十件。

### [T04 T05 T06](tests/case-93-trace/input.json) · 引脚反查、最少跨接路径与测点覆盖

U1 保留一个 NC 引脚。两次跨接可达 OUT，四个目标网络中两个有测点，OUT 无可用测点，VREF 未出现在网表。

### [T07 T08 T09](tests/case-94-lab/input.json) · 批次读数统计、相邻轮次漂移与复测队列

合成记录中 A 曾超限后恢复，B 仍超限，C 未测，D 缺读数。按序列号与测试项目列出六项待办，缺测不会按零计。

## v0.14.1 · 28 个流程模块和 28 个专项包

[打开两版联动报告示例](docs/报告/v0.14.1/工程联动示例.html) · [样例输入](tests/case-91-cross-review/input.json) · [使用说明](docs/工程复核.md)

在仓库根目录执行 `python -B -X utf8 src/engineering.py tests/case-91-cross-review/input.json`。示例把线束、LDO 与指示灯串联检查，并把领料记录与装配清单、测试序列号交叉核对。两版均使用合成数据，未操作实际 EDA 工程。

新增 M27 改版网表差异、M28 批次追溯，以及 S21 至 S28 的线束供电、稳压器、LED、RC、SPI、端接、PWM 和插件孔检查。通过主控、模型工具与本地脚本按需选用。

[工程复核指南](docs/工程复核.md) · [案例与验收表](docs/验收表.md) · [模型接入](docs/模型接入.md)

## v0.13.0 · 工程复核与版本对照

M19–M26 与 S15–S20 支持更细的约束检查。用 `baseline` 同时提交对照版本，查看本版新出现的异常、遗漏的检查和数值变化。支持无网络、无脚本的单文件 HTML 报告。

[离线报告示例](docs/报告/v0.13.0/工程复核示例.html) · [进阶使用指南](docs/工程复核.md) · [两版样例输入](tests/case-80-engineering-diff/input.json)

## v0.12.0 · 工程检查初版

新增 M19–M26 和 S15–S20，覆盖跨板连接、引脚分配、时序与装配、治具标定、批次追溯和电路参数复算。选择需要的检查，输入同一版设计参数，每项可独立运行。旧任务可以继续原流程。

[14 项检查的使用说明和样例](docs/工程复核.md) · [模型接入](docs/模型接入.md) · [案例与验证范围](docs/验收表.md)

用 Python 3.11+ 在仓库根目录试跑一组引脚与时序复核。命令只读合成输入，不需要安装 EDA 或配置模型密钥。

```text
python -B -X utf8 src/engineering.py tests/case-72-m26-coverage/input.json
```

## v0.11.0 工程规则复核

[两份方案逐项复核、测试结果与使用方法](docs/报告/v0.11.0/两份方案复核.md) · [测试点导出案例](tests/case-64-probe-export/run.py)

在仓库根目录运行 `python -B -X utf8 src/prompt_audit.py`，检查主控、全部流程模块、专项包及共享状态。提交前用 `python -B -X utf8 src/repo_guard.py --staged` 检查已暂存的文本和文件名。M11、M12 内置提交也会检查本次发布范围。压缩包、图片和其他二进制内容仍需单独核对。

## 用你常用的 AI 开始

**v0.10.0**　[多工况直流复核与故障演练](docs/多工况复核.md) · [离线示例报告](docs/报告/v0.10.0/S14.html) · [S14 技能](skills/eda-dc-scenarios/SKILL.md)

用 `python -B -X utf8 src/s14.py --example --html` 比较 7 种供电、阻值与开路条件。正常超限进入改图决策，演练影响单独列出。完工检查现在支持 `--history` 追溯同版记录。

**任务控制**　[全自动模式、装配选择和完工检查](docs/任务模式.md) · [改版复核技能](skills/eda-eco-review/SKILL.md) · [电源仿真记录](docs/报告/v0.9.0/spice.json)

在任务中说“开启全自动模式”，AI 会持续代选到本次任务结束。**可能误判需求、选错器件或造成返工及打样损失。** 随时说“结束全自动模式”即可恢复逐题确认。简单电路画图前单独选择插件、贴片或混合装配。设计完成后可分别选择校验和仿真。

**多模型接入**　[下载离线模型接入工作台](docs/模型接入助手.html) · [API、本地模型与 MCP 配置](docs/模型接入.md) · [测试记录和示例报告](docs/报告/v0.8.0/README.md)

首次接入可在工作台选择“接入向导”，选平台并填写模型 ID。点击“加入对照”可组合多款模型。复制的模型命令只预览，确认后手动添加 `--send`。有私有工程时，使用 `review` 在本机核对 BOM 或逐脚网表，选择是否仅发送计数。

- **日常聊天**　在 GitHub 打开上面的 HTML 文件，点 Download raw file，下载后双击打开。选择模块、填写脱敏问题，把提示词复制到常用助手。无需密钥。
- **编程助手**　在仓库根目录执行 `python -B -X utf8 src/eda_mcp.py --config`，用 `python -B -X utf8 src/eda_mcp.py --check` 验证本机握手，再在支持本地 stdio 的助手内导入生成的私有配置。可用于 TRAE、TeleAgent 等宿主的接入验证。
- **API 或本地部署**　运行 `python -B -X utf8 src/eda_ai.py list` 查看 14 个在线预设、Ollama 和自定义服务。支持 OpenAI、Claude、Gemini、DeepSeek、Kimi、千问、MiniMax、GLM、混元、豆包、小米 MiMo、Step 5、Space Bunny 和星辰 MaaS。预设数量不等于实测厂商数量。

接入层提供规划和本地只读工具。修改工程仍须按项目原流程获得授权并复核。新用户请使用自己的工程和仓库，切勿继承示例授权或上传密钥。

## 当前进度

**v0.6.1**　[原理图五种画法与项目规则](modules/M04.md) · [嘉立创 EDA 实画记录](docs/报告/原理图画法验证.md)

每次提问都可回答“随便”“我不知道”或“我不清楚”。AI 会说明本次选择和原因，并执行到下一次提问。**最终成品可能不理想**。下一题仍由你决定。

绘制新原理图前，先选标签画法、传统画法、标签画法+传统画法、随便或其它。例如选择“其它”后，可以说“按传统画法画，U1 第 2 脚用标签”。

**v0.6.0**　[下载 9 页工程复核与发布优化报告（PDF）](docs/报告/EDA-Upgrade-v0.6.0.pdf) · [查看 50 项隔离回归明细](docs/报告/v0.6.0/checks.json) · [打开双板复测记录](docs/报告/v0.6.0/README.md)

新版在独立副本中核对原理图与 PCB，能定位焊盘、走线、覆铜和叠层差异。两块 STM32 参考板的 517 个逻辑端点均已核对。对 9 类已知故障构造的 18 个样本全部被拦截。

[STM32F103C8T6 工程](projects/STM32F103C8T6/STM32F103C8T6/) · [STM32F103ZET6 工程](projects/STM32F103ZET6/STM32F103ZET6/) · [双板检查记录与预览](docs/报告/STM32双板检查.md)

两块四层开发板均已在嘉立创 EDA 专业版完成原理图和 PCB。客户端 ERC、DRC、飞线均为零。下载时请保留完整工程目录。当前为设计评审版，未做实物验证。

[查看 v0.5.0 升级与验证报告（PDF）](docs/报告/EDA-Upgrade-v0.5.0.pdf) · [回归记录核验](tests/case-41-regression/输入说明.md) · [按板数预筛物料](tests/case-42-bom/输入说明.md) · [同批交付复核](tests/case-43-release/输入说明.md)

28 个流程模块和 28 个专项包均已接入工具，共有 [91 个工具案例](docs/验收表.md)。验证范围随案例列出。

已集成 00 主控、[M01 启动与需求](modules/M01.md)、[M02 方案与选型](modules/M02.md)、[M03 手册研读](modules/M03.md)、[M04 原理图检查](modules/M04.md)、[M05 PCB 前置检查](modules/M05.md)、[M06 布局复核](modules/M06.md)、[M07 布线复核](modules/M07.md)、[M08 板级收尾](modules/M08.md)、[M09 DRC 闭环](modules/M09.md)、[M10 按需外壳](modules/M10.md)、[M11 交付发布](modules/M11.md)、[M12 收尾复盘](modules/M12.md)、[M13 服务器化部署](modules/M13.md)、[M14 脚本化流水线](modules/M14.md)、[M15 电源与仿真验证](modules/M15.md)、[M16 嵌入式软硬件协同](modules/M16.md)、[M17 首板故障联合诊断](modules/M17.md)和 [M18 元件功能手册](modules/M18.md)。两套 STM32 参考板使用 **L2 常规产品级、标准工程执行、A 入口**。当前状态见 [.eda-master/state.json](.eda-master/state.json) 和[交接备忘](.eda-master/handoff.md)。

S11 规则备份和 S13 资产采集通过官方 CLI 读取活动板文档源。M17 使用 M09 封存的指纹或同版 CLI 快照。旧版的工程文件路径和摘要无法代替新快照。见[案例 33](tests/case-33-cli-source/输入说明.md)。

**客户端实操修复**　M08、M09 按原生违规明细计数。M11 支持同一 CLI 会话切页后恢复原文档。M11、M14、M17、S11、S13 使用同一文档源核验规则，保留原始备份，仅消除已识别的 DOCHEAD 采集时钟和客户端随机值。升级后旧快照须重新采集。详见[案例 44](tests/case-44-native/输入说明.md)。

### v0.6.0 · 查看走线与改版差异

[下载 C8T6 离线图](docs/报告/v0.6.0/C8T6.html) · [下载 ZET6 离线图](docs/报告/v0.6.0/ZET6.html) · [双板数据与复测方法](docs/报告/v0.6.0/README.md)

下载 HTML 后直接打开，搜索 `HSE_IN` 并点击“定位”，可以看到晶振、主控及负载电容的连接。点右下角的引脚可切换到位号，再点引脚旁的网名返回网络。图中圆点是器件锚点，线长只计直线段。

**复测仓库参考板**　在有 Git 历史的本地仓库打开嘉立创 EDA 专业版，运行下列命令。工具从当前提交提取工程，在独立隐藏窗口核对原理图、PCB、飞线、叠层和参考板约束。工作区未提交的硬件变更不参与这项检查。

```powershell
python -B -X utf8 src/stm32/check_live.py C8T6 --report .local/check-c8
python -B -X utf8 src/stm32/check_live.py ZET6 --report .local/check-ze
```

**复测自己的副本**　把每个单板工程及关联文件单独放到仓库的 `.local` 子目录。工具会另建临时工作副本，核对文件指纹与会话归属，只关闭本次新建的窗口。第一条查当前版本，第二条只比较同源 PCB。两条命令可独立执行。

```powershell
python -B -X utf8 src/client_audit.py .local/demo/board.eprj3 --report .local/check-demo
python -B -X utf8 src/client_audit.py --compare-pcb .local/base/board.eprj3 .local/rev/board.eprj3 --report .local/compare-demo
```

不加 `--report` 只打印摘要。报告目标须为 `.local` 下尚不存在的直属目录。HTML 和 JSON 包含位号、网名及布局信息，请按设计数据保管。退出码 0 表示所查范围内未见差异，2 表示存在违规、待核或变更，1 表示检查未完成。两版对照跳过 ERC、DRC 与飞线，需另做全板检查。本工具不生成制造资料，不代替 M09 清单或实板验证。

**发布复核**　M11 逐一核对本次勾选的原生文件。内容变化会生成新的包目录。M11 和 M12 检查唯一的 GitHub 推送目标及对应拉取仓库。见[案例 48](tests/case-48-batch-guard/输入说明.md)。[上版客户端实操范围](docs/报告/嘉立创EDA实操验证-v0.5.3.md)保留供追溯。

## 装配定位与两版对照

[下载离线交互样例](tests/case-40-assembly/实际输出/Assembly.html) · [接入说明与筛选依据](docs/报告/开源项目接入与验证.md) · [案例 40](tests/case-40-assembly/输入说明.md)

**发布时自动核对**　同时勾选 BOM 和坐标时，M11 会在 `Manifest.json` 的 `assembly_review.pending` 逐位列出差异。只选两表时不额外生成装配图。仅 BOM 的插件、明确不贴或坐标表单列项都需要按工艺判断。改版时表间冲突的出现、变化和消除均进入优先复核。旧版双表包可用 `assembly.py --release` 读取，若缺新核对记录，请重新导出后再按新版验收。制造包检查覆盖命名、格式标识和独立钻孔文件，仍需核对层内容及钻孔位置。

M11 面板勾选 BOM、坐标和交互装配核对图，或在 M14 的发布输入中设置 `"selections": ["bom", "position", "assembly_map"]`。单文件 HTML 支持位号搜索、顶底层筛选和图表联动。下列命令用合成数据复现改版检查，检测到待核项时退出码为 1。输出目录必须是新目录。

```powershell
$d = "tests/case-40-assembly"
python -B -X utf8 src/assembly.py --bom "$d/after-bom.csv" --cpl "$d/after-cpl.csv" --netlist "$d/after-pins.json" --old-bom "$d/before-bom.csv" --old-cpl "$d/before-cpl.csv" --old-netlist "$d/before-pins.json" --out .local/assembly-demo
```

## M18 元件功能手册

M11 同时导出 BOM 和 Gerber 后会询问是否附带手册，默认否。选中后，手册与制造资料放在同一目录。双击单文件 HTML 可离线切换入门版和工程师版。没有同版解释时，仅生成 BOM 归类和位置。没有可读网表时跳过手册，原因记入交付清单。

[打开示例 PDF](tests/case-35-m18-manual/实际输出/v0.1-19f63899ca4d/指示灯演示板-元件功能手册-v0.1.pdf) · [下载后离线打开 HTML](tests/case-35-m18-manual/实际输出/v0.1-19f63899ca4d/指示灯演示板-元件功能手册-v0.1.html) · [接入和数据格式](docs/报告/M18-元件功能手册集成.md) · [案例 35](tests/case-35-m18-manual/输入说明.md)

## 一键回归与发布检查

**隔离回归**　推荐运行 `python -B -X utf8 src/checkup.py --isolated --jobs 4 --report`，随后用 `python -B -X utf8 src/checkup.py --verify` 核验。工具在仓库内新建临时目录，使用空的工程与导出目录，检查运行前后的程序、案例和原始输入。Git 测试只使用本地文件协议。隔离针对工程目录和测试材料，仍请只运行可信代码。

**按板数预筛 BOM**　`python -B -X utf8 src/m02.py --catalog tests/case-42-bom/parts.csv --bom tests/case-42-bom/bom.csv --boards 20` 可复现[合成案例 42](tests/case-42-bom/输入说明.md)。支持 UTF-8、带字节序标记的 UTF-16 和 GB18030，分隔符可用逗号、制表符或分号。明确不贴的位号单列，缺料号或装配标记不明时保留待核。每种工艺分别按 `max(单板位号数 × 板数 + 该批损耗, MOQ)` 估算。零 MOQ 按未知处理，短缺仅供预筛，正式下单前需核实数量与冲突项。

**M02 离线预筛**　从 [CDFER 数据源](https://github.com/CDFER/jlcpcb-parts-database) 将 Basic and Preferred Parts CSV 保存到 `.local/parts.csv`，运行 `python -B -X utf8 src/m02.py --catalog .local/parts.csv --lookup C14663 --needed 20 --package 0603`。也可将 `--lookup` 和后续参数换成方案 JSON 文件路径。结果保留原始时间与同料号多条记录，不会代替实时库存、MOQ、AVL 或手册核对。

[本轮优化与验证报告](docs/报告/主控与模块联动优化.md)列出 00 主控、M01～M18 和 S1～S13 的检查范围、使用方式与待验证项。

M14 的 `release` 输入沿用 M11 的 `manual.enabled`。没有预选时，交互终端在 BOM、Gerber 都取得后询问，非交互环境默认关闭。手册被跳过时，先核对流水线报告，修正输入后重跑。如要重新读取未变的输入，可用 M11 直接重试。

运行 `python -B -X utf8 src/checkup.py --verify` 可复核上次全量报告。M01 状态和 M12 自检同步显示原因。报告缺失、工具或案例文件变更时，请重跑带 `--report` 的全量回归。单独补充 README 或报告无需重跑。验证仅覆盖本地文件一致性，未认证运行者身份或实际安装的第三方包版本。

可用 `python -B -X utf8 src/checkup.py --jobs 4 --report` 并行回归。加 `--modules M14 M18 S9` 可只跑指定模块及公共检查。两种结果分别保存到 `.eda-master/local/checkup-full.json` 和 `checkup-selected.json`。`m01.py status` 的 `controller` 字段显示主控原文核验、规则指纹和案例缺口。

早期升级见[工具升级与全量回归](docs/报告/工具升级与全量回归.md)。在仓库根目录运行。已按下文安装过依赖时可以直接执行后三条检查命令。全量回归需要 Git 和 Node.js，本机验证使用 Windows 和 Python 3.12。

```powershell
New-Item -ItemType Directory -Force .local/tmp | Out-Null
$env:TEMP = $env:TMP = (Resolve-Path .local/tmp).Path
python -B -m pip install --no-compile --no-cache-dir --target .local/m10-deps -r src/requirements-checkup.txt
python -B -X utf8 src/checkup.py
python -B -X utf8 src/m01.py doctor --self-test
python -B -X utf8 src/m12.py --audit --online
```

- 第一条检查运行所有案例，每例默认限时 180 秒。失败时继续其余案例，最后返回非零退出码。临时工程、Git 测试和模拟响应仅用于工具验证。
- 第二条检查要求专业版已启动，使用单独的空会话测试桥接与器件库。
- 第三条检查通过 GitHub 匿名接口及已绑定的 SSH 仓库核对公开状态与分支。离线时省略 `--online`。本人发布视频后，在下方演示视频章节用 Markdown 链接并以“演示视频”为链接文字。程序只核对链接字段，视频内容仍需人工确认。

## 安装与启动检查

1. 安装 Git。如需执行硬件任务，在 Windows 安装并启动嘉立创 EDA 专业版。可用 `Get-Command lceda-pro.exe` 查找 CLI；若程序未加入 PATH，用已安装客户端的可执行文件路径替代命令名。
2. 在选定的父目录克隆仓库，再进入根目录。使用已有本地副本时直接进入该目录。

   ```powershell
   git clone https://github.com/ymm23596-gif/EDA-.git
   Set-Location EDA-
   ```

3. 在仓库根目录用 PowerShell 执行以下启动检查。

   ```powershell
   chcp 65001 | Out-Null
   $OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
   $env:PYTHONIOENCODING = 'utf-8'
   (Get-FileHash AGENTS.md).Hash -eq (Get-FileHash GEMINI.md).Hash
   Get-Content -Raw -Encoding utf8 .eda-master/state.json | ConvertFrom-Json
   Get-Content -Raw -Encoding utf8 .eda-master/handoff.md
   lceda-pro.exe --help | Out-String
   lceda-pro.exe doctor --help | Out-String
   lceda-pro.exe doctor | Out-String
   ```

## 检查与预期结果

| 启动检查 | 预期结果 | 运行记录 |
| --- | --- | --- |
| 两个 Agent 入口 | 两份主控包含用户增补，SHA-256 一致，比较返回 `True` | 已通过，并与用户提供的原文核对 |
| 恢复现场 | 能解析状态文件，与交接备忘中的活动模块和严谨度一致 | 仅 00 主控常驻，L2 已确认，等待 M01 |
| EDA 桥接 | `doctor` 返回 `ok=true`、`value.connected=true`，并核对桥接版本 | 首次复查未连接，最新[实机联调](tests/case-31-eda-doctor/实际输出/实机联调.json)已连接且版本匹配 |

## M01 的运行命令

先用 `python -B -X utf8 src/m01.py doctor` 确认连接、版本与结果通道。缺失回传能力、重复编号和非 CLI 所有的会话会阻止后续工程读取。启动专业版后运行 `python -B -X utf8 src/m01.py doctor --self-test`，核对接口并在隐藏空会话做中文读回和查库。运行 `python -B -X utf8 tests/case-31-eda-doctor/run.py` 复现离线故障测试。[案例 31 和实机结果](tests/case-31-eda-doctor/输入说明.md)。


本地工具使用 Python 3.11 或以上版本，工程专用依赖见各模块。以下命令均在仓库根目录运行。客户端未加入 PATH 时，可在 doctor 命令后用 `--client` 指定其可执行文件。

```powershell
python -B -X utf8 src/m01.py status
python -B -X utf8 src/m01.py doctor
python -B -X utf8 tests/case-01-m01-startup/run.py
```

status 返回当前阶段、首个案例设置、交接和黑名单。doctor 在桥接连通时返回 0，在桥接断开、版本不匹配或结果通道明确不可用时返回 2；客户端调用或解析失败时返回 1。M01 实测已与本机桥接连通，诊断会话已关闭。[环境实测记录](docs/报告/M01-启动模块集成.md)

个人知识保存在本仓库的本机忽略目录。用 `python src/m01.py knowledge add knowledge "条目内容"` 新增，`knowledge list knowledge` 列出，`knowledge edit knowledge 编号 "新内容"` 修改，`knowledge delete knowledge 编号` 删除。后三条均接在 `python src/m01.py` 后。分类可选 `knowledge`（知识）、`dna`（设计偏好）、`blacklist`（新增黑名单）。

[案例 01](tests/case-01-m01-startup/输入说明.md) 的预期结果为成功恢复交接、读取主控黑名单、三类条目增删改查通过，跨类别操作和空文本被拒绝。案例在独立数据上运行。[目标验收表](docs/验收表.md)

## 工程交接和重跑

实际板卡的需求已确认并写入 M01 后，可在 M02～M08 的完整检查命令后追加 `--record`，例如 `python -B -X utf8 src/m02.py projects/plan.json --record`。M09 继续自动登记。省略该选项保留 M02～M08 原有行为。示例、查库和快照不能写入工程状态。

登记只接受本次检查生成的结果。程序持写锁重新核对版本，保存变更前的状态和交接到忽略目录 `.eda-master/local/checkpoints/`。通过后可从 `src/m01.py status` 查看下一步。上游结果变化时旧的下游结论和发布状态失效，已交付文件保留。正常返回未通过时登记待处理结果，参数错误、会话中断等异常不会冒充新的检查结论。参见[案例 32](tests/case-32-workflow/输入说明.md)。

## M02 方案卡与器件库

在根目录运行以下命令。第一条在硬件需求暂缓时显示等待状态。第二条返回合成方案卡和待确认项，预期退出码为 2。第三条运行[案例 02](tests/case-02-m02-selection/输入说明.md)，预期模拟确认通过，并逐项拦截 13 组异常，退出码为 0。

```powershell
python -B -X utf8 src/m02.py
python -B -X utf8 src/m02.py --example tests/case-02-m02-selection/plan.json
python -B -X utf8 tests/case-02-m02-selection/run.py
```

### 查库

有已归属本任务的活动 CLI 会话时，用下列命令查询本机编辑器的系统库。将 `SESSION_ID` 换成本次会话 ID，按需用 `--client` 指定程序。每页最多 3 项，下一页追加 `--offset 3`。优先查基础库可在关键词里加 `basic`。命中结果要核对器件参数和封装，库存与起订量另取商城证据。[实机回读记录](docs/报告/M02-方案与选型模块集成.md)

```powershell
python -B -X utf8 src/m02.py --library "10k 0402" --session SESSION_ID
```

### 复核项目方案

启动硬件案例并确认 M01 需求后，参照[输入结构](tests/case-02-m02-selection/plan.json)准备项目数据。使用 `data_kind=project`，去掉样例时间与样例上下文，按本次项目重新采集证据。执行 `python -B -X utf8 src/m02.py 方案.json`。程序从状态文件读取等级、协作模式和需求基线。

- 填入本次复核起点、带时区的查询时间、立创商城来源与同一采购料号的库存、MOQ。以 `LCSC-CN` 标记国内商城，保留可复查的来源。输入记录的真实性和时效需在实际选型时核实。
- 使用手册与编辑器逐脚数据，按引脚号记录名称，焊盘用原始编号列表。多个物理焊盘共用编号等特殊封装会进入人工复核。工艺边界使用本项目板厂提供的范围，热账以相同工况下各热点最高温度为判据。
- 工具用 `proposal_id` 标记方案版本。用户确认后，把该值写入输入的 `confirmed_id` 并用 `confirmation_ref` 记录依据。变更器件、用量、工艺或预算会使原确认失效。特种工艺还要在 `process` 内记录单独确认。
- 退出码 0 表示输入规则通过，2 表示待确认或证据待补，1 表示数据或接口异常。结果输出到终端，包含方案卡、问题、手册清单和交接数据。项目复核通过后由执行者对照证据更新工程基线。

## M03 手册研读与逐脚追溯

运行[案例 03](tests/case-03-m03-manuals/输入说明.md)可查看三种研读等级。示例预期有 1 颗必读、3 颗完成库核对。回归脚本逐项验证 20 组应拦截的异常，另查旧方案版本、陪练说明和知识复用。

```powershell
python -B -X utf8 src/m03.py --example tests/case-03-m03-manuals/plan.json tests/case-03-m03-manuals/evidence.json
python -B -X utf8 tests/case-03-m03-manuals/run.py
```

### 实际工程的使用顺序

1. M02 方案中用 `category` 标注元件类别，缺省时读取 `role`。关键物料、用户指定的 `user_required`、贵价核心元件 `expensive_core` 和未知类型默认必读。普通 LDO 等进入快速核对。选型确认后，执行者在状态文件的 `selection` 中记录 `confirmed_id` 和 `required_manuals`。
2. 按用户 PDF、内置库、厂商官网、网络检索的顺序核对来源和版本。安装了可选包 `pypdf` 的环境可执行 `python -B -X utf8 src/m03.py --pdf 手册.pdf --pages 1 3 5`，按物理页码读取文字和文件指纹。电路图、曲线与表格需对照原页判读。
3. 参照[研读证据结构](tests/case-03-m03-manuals/evidence.json)，两份工程输入都使用 `data_kind=project`。用 M02 方案编号关联研读记录。填写每项结论和页码或章节，核对手册与编辑器的引脚类型、名称、编号和焊盘。类型采用一致的分类名称。库不符时，先修正库并回读，重新确认变更后的选型。
4. 执行 `python -B -X utf8 src/m03.py 方案.json 研读记录.json`。通过时输出追溯表、M04 绘图要点和 M05 强制布局规则，实际项目的必读要点自动写入本地个人库。运行 `python -B -X utf8 src/m03.py --recall 完整型号` 可调出同型号记录，复用前核对版本、封装及本次工况。
5. 退出码 2 表示待补证据，1 表示输入或版本错误。通过后执行者将 `datasheets_read` 和 `library_checks` 写入项目状态，并将 `handoff` 内容交给 M04 和 M05。当前检查针对提交的研读和库记录，结论准确性由研读者对照原件确认。

## M04 原理图检查与交接

[案例 04](tests/case-04-m04-schematic/输入说明.md)使用双页合成记录。第一条命令展示需求覆盖、NC 清单、风险和交接内容。第二条应拦截 40 组异常，另验警告分级、会话范围和深度电源项目路由。

```powershell
python -B -X utf8 src/m04.py --example tests/case-04-m04-schematic/plan.json tests/case-04-m04-schematic/evidence.json tests/case-04-m04-schematic/drawing.json
python -B -X utf8 tests/case-04-m04-schematic/run.py
```

### 工程运行方式

1. 经 M03 放行后，执行者把 `review_ready`、`proposal_id`、`handoff` 同步到状态文件的 `manual_review`。根据[原理图模块](modules/M04.md)和逐件要点，使用官方 CLI 完成工程操作。当前 Python 命令负责检查和交接。
2. 按[图页记录结构](tests/case-04-m04-schematic/drawing.json)整理本版原理图读回数据，各输入使用 `project`，省去 `fixture_erc`。图页 UUID 须与实际原理图对应。坐标统一换算为左上原点、向右向下递增的同一单位。矩形为左、上、右、下，器件框包含图形和文字，标签锚点缺省取左下角。多部件按物理位号汇总，用 `unit_pins` 记录部件到引脚的映射。
3. 激活目标原理图，用本任务的活动 CLI 会话运行 `python -B -X utf8 src/m04.py 方案.json 研读记录.json 原理图记录.json --session SESSION_ID`。必要时追加 `--client` 指定客户端。工具等待文档同步，核对图页身份，读取 `SCH_Drc.check(true, false, true)` 的详细结果。检查范围为当前原理图。
4. 有预览能力时，先取得导出授权，在 ERC 零错误后导出并逐页复核。用返回的 `fingerprint` 绑定核验记录。填写 `visual.approved` 和 `visual.pages`，按页 UUID 记录 PNG/SVG、`review_ref` 和框线压字、标注遮挡、连线交叉、疏密、超图框、清晰度六项的检查通过标记。能力不可用时记录原因，保留几何检查盲区。M14 的 `auto_nc` 清单须按本版指纹和实际引脚确认。
5. 退出码 2 表示存在阻断项，1 表示输入、版本或接口异常。只有 `review_ready=true` 时才生成交接。执行者将版本、覆盖表和风险写回状态。原生检查读取图页与电气检查结果，其余几何、网络和预览信息依据所提交的记录，仍需对照工程核实。

## M05 PCB 前置检查

[案例 05](tests/case-05-m05-stackup/输入说明.md)从四层合成输入检查网表同步、板框、叠层、板厂能力、规则、过孔和阻抗。第一条命令预期返回 CLK12M 单端解析估算 49.0078 Ω。第二条回放 42 组异常，另验证两层低速、M15、差分和模拟 CLI 回读。

```powershell
python -B -X utf8 src/m05.py --example tests/case-05-m05-stackup/m04.json tests/case-05-m05-stackup/pcb.json
python -B -X utf8 tests/case-05-m05-stackup/run.py
```

### 工程运行方式

1. 将完整 M04 工程检查结果记入状态文件的 `schematic`。若路由为 M15，须有同一原理图指纹的 `power_review` 放行记录。早期交接缺少逐脚网表时先复跑 M04。
2. 首次 PCB 通过原理图导入，改图后在同一关联板更新。参照[检查记录](tests/case-05-m05-stackup/pcb.json)填写 `data_kind=project` 和目标 `pcb_uuid`。在 PCB 激活且会话归属确认后，运行 `python -B -X utf8 src/m05.py pcb.json --session SESSION_ID --snapshot` 获取叠层、规则、网络规则、网表和指纹，按需以 `--client` 指定客户端。
3. 根据原生结果逐项整理记录，保留导入回执、板厂确认及实时 DRC 核验依据，将指纹填入 `readback_sha256`。改动后重新读取。命令 `python -B -X utf8 src/m05.py pcb.json --session SESSION_ID` 复查指纹并校验记录。退出码 0 为复核通过，2 为待处理，1 为输入或接口异常。
4. 工具将显式的层号按 1 起算，尺寸统一使用 mm。板厂 `max_aspect` 指孔深除以成品孔径的上限。微带 H 取相邻介质厚度，带状线 H 由受控叠层记录提供并注明定义。差分目标、线距与耦合计算依据单独提供。M06 接收叠层和结构约束，M07 继承规则和阻抗记录。

当前工具只读核验。工程导入与规则写入由执行者按模块协议操作；原生数据整理、实时 DRC 开关及板厂证据须对照核实。[记录与人工接力说明](docs/报告/M05-PCB前置模块集成.md)

## M06 布局复核

[案例 06](tests/case-06-m06-layout/输入说明.md)使用 12 个模拟器件与五个功能区，演示异形板框检查、装配复核、三级问题清单和 M07 交接。预期板面积 5850 mm²，三条候选路径满足几何约束，44 组异常停止交接。[查看分区示意图](tests/case-06-m06-layout/实际输出/分区图.svg)

在仓库根目录运行以下命令。首次安装依赖时将临时文件和依赖放在仓库忽略的目录下。已安装时可从设置 PYTHONPATH 开始。

```powershell
New-Item -ItemType Directory -Force .local/m06-tmp
$env:TEMP = (Resolve-Path .local/m06-tmp).Path
$env:TMP = $env:TEMP
python -B -m pip install --no-cache-dir --target .local/m06-deps -r src/requirements-m06.txt
$env:PYTHONPATH = (Resolve-Path .local/m06-deps).Path
python -B -X utf8 src/m06.py --example tests/case-06-m06-layout/m05.json tests/case-06-m06-layout/layout.json
python -B -X utf8 tests/case-06-m06-layout/run.py
```

实际工程的 M05 通过后，将完整检查结果填入状态文件的 `pcb_preflight`。在已确认归属的会话激活关联 PCB，执行 `python -B -X utf8 src/m06.py --session SESSION_ID --snapshot` 读回位置。按[输入说明](tests/case-06-m06-layout/输入说明.md)整理同版记录后用 `python -B -X utf8 src/m06.py layout.json --session SESSION_ID` 复核。可追加 `--dxf board.dxf --layer OUTLINE` 从指定图层读取外框，或追加 `--map` 将标准输出切换为 SVG。工程预览与装配检查步骤见[M06 报告](docs/报告/M06-布局模块集成.md)。

## M07 布线复核

[案例 07](tests/case-07-m07-routing/输入说明.md)按逐脚网表、已登记焊盘、走线、圆弧和过孔还原连接，检查坏线、间距、关键网络及布线指标。预期合成案例 6/6 网络连通、3 个过孔、时钟换层 1 次、差分对内偏差 0 mil。另有 57 组异常阻止交接。[查看量化对标表](tests/case-07-m07-routing/实际输出/布线量化对标表.md)

复用 M06 的几何依赖。进入仓库根目录执行以下命令。

```powershell
$env:PYTHONPATH = (Resolve-Path .local/m06-deps).Path
python -B -X utf8 src/m07.py --k14
python -B -X utf8 src/m07.py --example tests/case-07-m07-routing/m06.json tests/case-07-m07-routing/routing.json --table
python -B -X utf8 tests/case-07-m07-routing/run.py
```

去掉第二条 Python 命令中的 `--table` 可查看完整 JSON。实际工程读取前须将同版 M05、M06 的工程检查结果分别记入 `pcb_preflight` 和 `layout`。只读快照、证据核对和 M08 交接见 [M07 报告](docs/报告/M07-布线模块集成.md)。

## M08 板级收尾与 DFM 复扫

[案例 08](tests/case-08-m08-finishing/输入说明.md)直接读取案例 07 的合成结果，检查覆铜、泪滴工序、丝印、阻焊、钢网、测试点和拼板。首次检查预期定位 U1.1 的两项钢网问题并返回 2。应用模拟方案 A 后复扫返回 0。另有 59 组异常应阻止交接。[复扫对照与阻抗表](tests/case-08-m08-finishing/实际输出/复扫与阻抗表.md)

复用 M06 安装的几何依赖。在仓库根目录运行以下命令。

```powershell
$env:PYTHONPATH = (Resolve-Path .local/m06-deps).Path
$p = 'tests/case-08-m08-finishing'
$u = 'tests/case-07-m07-routing/实际输出/结果.json'
python -B -X utf8 src/m08.py --example $u "$p/before.json" --table
python -B -X utf8 src/m08.py --example $u "$p/finish.json" --before "$p/before.json" --table
python -B -X utf8 "$p/run.py"
```

去掉 `--table` 可查看完整 JSON。真实工程的版本绑定、原生读回与人工取证见 [M08 报告](docs/报告/M08-板级收尾模块集成.md)。

## M09 DRC 闭环

[案例 09](tests/case-09-m09-drc/输入说明.md)将两个模拟丝印移入焊盘区域，按当前几何重新检查，恢复后分别得到 1 项和 0 项违规。L2 清单核对 51 项，确认文件同时列出两次修复的病因解析卡。[模拟清零确认](tests/case-09-m09-drc/实际输出/DRC零错误确认.md)

```powershell
$env:PYTHONPATH = (Resolve-Path .local/m06-deps).Path
$p = 'tests/case-09-m09-drc'
$u = 'tests/case-08-m08-finishing/实际输出/结果.json'
python -B -X utf8 src/m09.py --example $u "$p/review.json" --report --teach
python -B -X utf8 src/m09.py --lookup 印刷模糊
python -B -X utf8 "$p/run.py"
```

工程写回、证据格式与回归条件见 [M09 报告](docs/报告/M09-DRC闭环模块集成.md)。

## M10 按需外壳

M09 放行后询问固定方式和导出需求。案例提供卡扣、螺丝柱和滑轨三种结构，支持分件导出 STL、3MF、STEP。[案例预览](tests/case-10-m10-enclosure/实际输出/Preview.png) · [工程输入与验证范围](docs/报告/M10-3D外壳模块集成.md)

在仓库根目录使用 Python 3.12 安装本地建模依赖并运行示例。

```powershell
New-Item -ItemType Directory -Force .local/tmp | Out-Null
$env:TEMP = $env:TMP = (Resolve-Path .local/tmp).Path
python -B -m pip install --no-compile --no-cache-dir --only-binary=:all: --target .local/m10-deps -r src/requirements-m10.txt
$env:PYTHONPATH = (Resolve-Path .local/m10-deps).Path
$p = 'tests/case-10-m10-enclosure'
$u = 'tests/case-09-m09-drc/实际输出/结果.json'
python -B -X utf8 src/m10.py --example $u
python -B -X utf8 src/m10.py --example $u "$p/request.json"
python -B -X utf8 "$p/run.py"
```

在实际工程完成 M09 后，使用 `python -B -X utf8 src/m10.py request.json --layout layout.json --session SESSION_ID`，将参数替换为同版工程输入及 PCB 会话。成功时文件写入 `exports/enclosure/`。

## M11 交付发布

工具发布标签为 **v0.1-M11**。案例默认勾选 BOM、阻抗控制表、交付报告，共三件产物和一个带哈希的清单。加 `--panel` 可更改勾选。工程版的会话、发布、基线登记及扩展文件说明见 [M11 报告](docs/报告/M11-交付发布模块集成.md)。

```powershell
python -B -X utf8 src/m11.py --example
python -B -X utf8 src/m11.py --example --check
python -B -X utf8 tests/case-11-m11-release/run.py
```

[案例 11 输入](tests/case-11-m11-release/输入说明.md) · [预期结果](tests/case-11-m11-release/预期结果.md) · [实际回归记录](tests/case-11-m11-release/实际输出/结果.json)

## M12 收尾复盘

[案例 12](tests/case-12-m12-closeout/输入说明.md)复核 M11 样例包和 M09 风险，输出带证据边界的[收尾报告](tests/case-12-m12-closeout/实际输出/收尾报告.md)。回归覆盖三个级别、十种模板、十二组异常和本地经验版本。实际归档与 Git 同步步骤见 [M12 集成报告](docs/报告/M12-收尾复盘模块集成.md)。

```powershell
python -B -X utf8 src/m12.py --example
python -B -X utf8 tests/case-12-m12-closeout/run.py
python -B -X utf8 src/m12.py --audit
```

## M13 服务器化部署与无人值守

[案例 13](tests/case-13-m13-server/输入说明.md)离线验证服务定义、通道确认、暂停、共享锁争用、截图调用和阶段缓存。预期拦截 14 类异常，同一只读计划第二次命中缓存。[实际结果](tests/case-13-m13-server/实际输出/结果.json) · [服务部署及人工接力](docs/报告/M13-人工接力操作单.md)

```powershell
python -B -X utf8 tests/case-13-m13-server/run.py
node --check src/m13_openclaw/index.js
```

## M14 脚本化流水线

运行 `python -B -X utf8 src/m14.py --example --full` 复现四阶段模拟，再去掉 `--full` 验证缓存。真实工程须复核 autoNC、写入范围和原生读回。详见[案例 14](tests/case-14-m14-authoring/输入说明.md)、[阶段报告](tests/case-14-m14-authoring/实际输出/Report.md)和[适用范围](docs/报告/M14-脚本化流水线模块集成.md)。

## M15 电源与仿真验证

用 `python -B -X utf8 src/m15.py --example` 复验两级降压电源。支持 ngspice 降阶仿真，缺工具时标记解析估算。参见[案例 15](tests/case-15-m15-power/输入说明.md)、[仿真报告](tests/case-15-m15-power/实际输出/电源与仿真验证报告.md)与[模型边界](docs/报告/M15-电源与仿真验证模块集成.md)。

## M16 嵌入式软硬件协同

运行 `python -B -X utf8 src/m16.py --example --compile` 生成 ARM 和 RISC-V 两版 C11 BSP。使用 Zig 时交叉编译到目标文件。参见[案例 16](tests/case-16-m16-bsp/输入说明.md)、[引脚复用表](tests/case-16-m16-bsp/实际输出/a3ab91cd8062f943/PinMux.md)、[迁移清单](tests/case-16-m16-bsp/实际输出/a3ab91cd8062f943/Migration.md)与[在环接力](docs/报告/M16-嵌入式软硬件协同模块集成.md)。

## M17 首板故障联合诊断

运行 `python -B -X utf8 src/m17.py --example` 复现合成死机案例。程序核对网表、布线路径、合成波形与模拟板照标注，输出[诊断报告](tests/case-17-m17-diagnosis/实际输出/Report.md)和[待确认 ECO](tests/case-17-m17-diagnosis/实际输出/ECO.md)。详见[案例 17](tests/case-17-m17-diagnosis/输入说明.md)和[适用范围](docs/报告/M17-首板故障联合诊断模块集成.md)。实际诊断须先完成 S7，当前专项正文待提供。

## S1 安规专项包

[S1 原文](modules/S1.md)已接入 M01 识别和 M04～M11 工程检查，并覆盖 M14 流水线。运行 `python -B -X utf8 src/s1.py --example` 查看网络对预检。详见[案例 18](tests/case-18-s1-safety/输入说明.md)和[适用范围与人工接力](docs/报告/S1-安规专项包集成.md)。当前未进行实际安规试验。

## S2 EMC 专项包

[S2 原文](modules/S2.md)已接入 M05 的触发判断、M06 布局、M07 布线、M14 流水线和 M11 发布复核。运行 `python -B -X utf8 src/s2.py --example` 查看合成 CAN 接口的间距结果。详见[案例 19](tests/case-19-s2-emc/输入说明.md)和[检查范围](docs/报告/S2-EMC专项包集成.md)。实板 EMC 尚未验证。

## S3 BGA 专项包

[S3 原文](modules/S3.md)已接入 M05、M06、M07、M14 和 M11。运行 `python -B -X utf8 src/s3.py --example` 复算 0.65 mm 狗骨扇出。参见[案例 20](tests/case-20-s3-bga/输入说明.md)和[球距、孔环与制造交接](docs/报告/S3-BGA专项包集成.md)。0.35 mm 原例仍缺一层定义，真实工程待确认。

## S4 高速接口专项包

[S4 原文](modules/S4.md)已接入 M05～M07 和 M14。运行 `python -B -X utf8 tests/case-21-s4-highspeed/run.py`，复核 USB、Type-C、以太网及 RMII/RGMII 的合成边界和超长拦截。参见[案例 21](tests/case-21-s4-highspeed/输入说明.md)及[验证范围](docs/报告/S4-高速接口专项包集成.md)。

## S5 柔性板专项包

[S5 原文](modules/S5.md)已接入 M05～M12 和 M14。运行 `python -B -X utf8 tests/case-22-s5-flex/run.py`，复核六层刚挠叠层、弯折半径及弯折区禁布。参见[案例 22](tests/case-22-s5-flex/输入说明.md)和[证据边界](docs/报告/S5-柔性板专项包集成.md)。挠曲寿命及组装后阻抗待实测。

## S6 应用专题包

[S6 原文](modules/S6.md)列出 8 个编号流程、7 个应用专题和 6 个深化专题。运行 `python -B -X utf8 src/s6.py` 查看各阶段字段，运行 `python -B -X utf8 tests/case-23-s6-applications/run.py` 复核组合触发、预算、等长组与散热铜面积。参见[案例 23](tests/case-23-s6-applications/输入说明.md)和[专题对照表](docs/报告/S6-应用专题包集成.md)。

## S7 样机安全与产品安全包

[S7 原文](modules/S7.md)已接入 M01、M11、M12、M14、M16 和 M17。运行 `python -B -X utf8 src/s7.py` 查看产品安全适用性，运行 `python -B -X utf8 tests/case-24-s7-safety/run.py` 复核模拟异常。程序只审核记录，无法控制物理断电。参见[案例 24](tests/case-24-s7-safety/输入说明.md)和[安全边界](docs/报告/S7-样机安全与产品安全包集成.md)。

## S8 量产与供应链包

[S8 原文](modules/S8.md)已接入物料选型、发布和收尾流程。试产与量产分开判定，量产检查同版 FAI、供应链准备度和 8D 关闭记录。运行 `python -B -X utf8 tests/case-25-s8-supply/run.py` 复核[案例 25](tests/case-25-s8-supply/输入说明.md)。详见[集成报告](docs/报告/S8-量产与供应链包集成.md)。

## S9 GA 多智能体与 Skill 沉淀

[S9 原文](modules/S9.md)已接入 M01 启动检查、M13 微信确认、M14 流水线与 M12 复盘。授权的本地 GA 通过[结构化任务单](tests/case-26-s9-agents/输入说明.md)复核 M04、回读 M05 或调用 M14。[Hermes 接入技能](skills/pcbagent-integration-hermes/SKILL.md)说明了入口与权限。

运行 `python -B -X utf8 tests/case-26-s9-agents/run.py`。预期拦截 9 类无效请求、暂停 3 类异常，临时技能升级到 v2。模拟结果和实际接入条件见[集成报告](docs/报告/S9-GA多智能体与Skill沉淀专项包集成.md)。

## S10 跨手册语义与安全裕量审查

[S10 原文](modules/S10.md)已接入 M09 和交付流程。实际 L2/L3 工程在 M09 清零后自动审查。随时可用 `python -B -X utf8 src/s10.py projects/review.json --report` 只读核查。参见[参数表说明](tests/case-27-s10-margins/输入说明.md)和[集成报告](docs/报告/S10-跨手册语义与安全裕量审查包集成.md)。

运行 `python -B -X utf8 tests/case-27-s10-margins/run.py`。预期正常组 10 行通过，[越限组](tests/case-27-s10-margins/实际输出/越限-安全裕量审查单.md)列出 15 条缺陷与 2 条风险，缺资料组暂停放行。

## S11 复杂芯片建库与规则提取

[S11 原文](modules/S11.md)已接入 M03。按[案例说明](tests/case-28-s11-library/输入说明.md)准备 PDF 与字段映射，复核图示后生成分框符号、焊盘、钢网、热孔坐标和抽检表。M05 起按实际 PCB 核对原生规则。支持范围及写回步骤见[集成报告](docs/报告/S11-复杂芯片建库与规则提取工厂包集成.md)。

运行 `python -B -X utf8 tests/case-28-s11-library/run.py`。预期三方各 101 脚、16 个钢网开窗、9 个热孔，拦截 15 类异常。测试使用虚构手册和模拟编辑器。

## S12 断供替代与多变体重构

[S12 原文](modules/S12.md)已接入选型、改版、回归和交付流程。按[案例说明](tests/case-29-s12-variants/输入说明.md)生成同源版本树、ECO 和 M04、M07 草稿。真实工程更换库器件及复核步骤见[集成报告](docs/报告/S12-断供替代与多变体重构包集成.md)。

运行 `python -B -X utf8 tests/case-29-s12-variants/run.py`。预期三个变体分别完成模拟回归，拦截 25 项异常。查看[变体差异与回归](tests/case-29-s12-variants/实际输出/变体差异与回归.md)。案例只使用合成器件和模拟编辑器。

## S13 历史工程资产挖掘与跨板移植

[S13 原文](modules/S13.md)已接入 M02～M12。按[案例说明](tests/case-30-s13-reuse/输入说明.md)从模拟 PCB 快照提取历史子电路，重算反馈、滤波和保护参数，生成目标板逐脚连接及局部布局草稿。真实工程采集和实测登记步骤见[集成报告](docs/报告/S13-历史工程资产挖掘与跨板移植包集成.md)。

运行 `python -B -X utf8 tests/case-30-s13-reuse/run.py`。预期提取 6 个器件、4 个外部端口，拦截 30 项异常。[回归结果](tests/case-30-s13-reuse/实际输出/结果.json)保留“参考级”标签。

## 工程文件

模块指令位于 `modules/`，实现脚本位于 `src/`，原生工程位于 `projects/`，经用户选择的导出物位于 `exports/`。各模块的完成报告保存在 `docs/报告/`。

## 演示视频

[拍摄脚本与素材清单](docs/视频脚本.md)已含六段分镜、素材、命令及预期结果。发布链接由用户录制并发布后回填。

#嘉立创EDA AI生态热身赛
