---
name: pcbagent-integration-hermes
description: 将 hermesAgent 通过 pcbagent.integration.hermes 接入 EDA 智绘大师的本地 S9 任务单。用于授权的工程交接、CLI 复核和 M14 流水线。
---

# pcbagent.integration.hermes

在已绑定的 EDA 工程仓库根目录执行。先读 `.eda-master/state.json` 和 `.eda-master/handoff.md`，运行 `python -B -X utf8 src/m01.py status` 核对技能版本与前置检查。冲突时停止，不能用聊天记录补造工程事实。

1. 按 [S9 任务单](../../tests/case-26-s9-agents/输入说明.md) 组织本地 JSON。入口填 `pcbagent.integration.hermes`，执行者填实际本地 GA，通道单独登记。禁止把令牌、聊天历史或工程文件发送到外部服务。
2. 用 `python -B -X utf8 src/s9.py --ticket projects/ga-local/task.json` 预览，向规划者报告目标、允许操作、门禁和摘要。只有已授权执行者才能带批准的 `--run` 摘要提交。微信任务走 M13 身份验证和一次性确认。
3. 遇到占锁只读等待。M14 仍需各自的 autoNC 与写入确认，禁止自行填充确认值。工具报错时交回失败阶段和接力选项，回滚待核实时先停机检查。
4. 以 S9 回读结果和最新交接文件报告执行状态。评测数据不等于硬件验收。
