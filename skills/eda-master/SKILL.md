---
name: eda-master
description: 使用 EDA 智绘大师的公开模块、接线计划、BOM 和网表核对、安全的只读工具及同题验证流程。
---

先在仓库根目录读取 AGENTS.md。只使用当前用户明确授权的工程。没有授权时使用公开样例。始终区分模型建议、给定数据上的计算和真实客户端检查。

在具备本地执行权限的宿主里，优先使用本仓库的 .local/desktop/runtime/python.exe（有则替换下列 python）。运行 `python -B -X utf8 src/eda_agent.py setup --mcp --eda`，按返回值分别判断 MCP 与专业版连接。只在可信宿主本地导入结果中 mcp.config 指向的文件，禁止在聊天里展示或上传。采用当前模型会话，无需再调用付费 API。用 `python -B -X utf8 src/eda_agent.py catalog` 查编号和源码。向 `src/eda_agent.py prompt M04` 的标准输入提供脱敏任务，按输出结构组织 JSON，再送入 `src/eda_agent.py review`。有本地桌面时可加 --desktop 交用户审核。模型无权代用户批准写入。

1. 查询 `eda_module`，参数 code 可为 M00、M01 至 M28 或 S1 至 S28。只取本次所需模块。
2. 询问时提供“随便（我不知道 / 我不清楚）”，明确提示“由 AI 根据现有约束决定，最终成品可能不理想。仅本题有效，下一题仍会询问。”绘图前用 `eda_styles` 展示五项，用户选择后才运行 `eda_wiring`。
3. 在授权输入范围内使用 `eda_bom`、`eda_pins`、`eda_impedance`。逐项核对参数。模型不得获得凭据、任意命令或工程写权。不要把未验证项标成通过。
4. 无 MCP 时在本机运行 `python -B -X utf8 src/eda_ai.py local`，输入 JSON，例如 `{"tool":"styles","arguments":{}}`。
5. 比赛验证时用 `eda_sample` 取题，独立答题后将 JSON 作为 answer 传给 `eda_grade`。保留原答复、模型名称与版本、宿主记录及运行命令。厂商去重，单纯运行校验器不证明模型身份。
6. 用 `python -B -X utf8 src/checkup.py --plan --parts M19 S15 G14 T20 MCP` 列出验证范围。去掉 --parts 及编号可查看全部 100 项。执行定向验证时将 --plan 改为 --isolated。局部结果不能替代全量验证。
7. M19 至 M28 和 S15 至 S28 用 eda_engineering 复核参数。G01 至 G26、T01、T04、T07 和 T10 至 T20 用 eda_workbench 计算，先查 --catalog 确认单位和字段。旧版输入用 baseline 传递，未运行仍须跟进。禁止把样例直接作为工程输入。
