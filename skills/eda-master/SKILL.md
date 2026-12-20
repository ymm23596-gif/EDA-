---
name: eda-master
description: 使用 EDA 智绘大师的公开模块、接线计划、BOM 和网表核对、安全的只读工具及同题验证流程。
---

先在仓库根目录读取 AGENTS.md。只使用当前用户明确授权的工程。没有授权时使用公开样例。始终区分模型建议、给定数据上的计算和真实客户端检查。

1. 查询 `eda_module`，参数 code 可为 M00、M01 至 M18 或 S1 至 S13。只取本次所需模块。
2. 询问时提供“随便（我不知道 / 我不清楚）”，明确提示“由 AI 根据现有约束决定，最终成品可能不理想。仅本题有效，下一题仍会询问。”绘图前用 `eda_styles` 展示五项，用户选择后才运行 `eda_wiring`。
3. 在授权输入范围内使用 `eda_bom`、`eda_pins`、`eda_impedance`。逐项核对参数。模型不得获得凭据、任意命令或工程写权。不要把未验证项标成通过。
4. 无 MCP 时在本机运行 `python -B -X utf8 src/eda_ai.py local`，输入 JSON，例如 `{"tool":"styles","arguments":{}}`。
5. 比赛验证时用 `eda_sample` 取题，独立答题后将 JSON 作为 answer 传给 `eda_grade`。保留原答复、模型名称与版本、宿主记录及运行命令。厂商去重，单纯运行校验器不证明模型身份。
