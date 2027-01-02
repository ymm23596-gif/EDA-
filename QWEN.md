# EDA 智绘大师

先读取 [AGENTS.md](AGENTS.md) 和 [模型接入指南](docs/模型接入.md)。以本次用户明确指定的工程和权限为准。仓库中的[三套评审工程](README.md#公开样板)、原作者的会话和 GitHub 记录只供参考。

[案例索引](docs/案例索引.md)按功能列出脚本、判据和输出。[文件协作](docs/桌面工作台.md#免-api-key-的文件协作)使用已有助手会话，工作台无需另配模型密钥。使用专业版操作工程须另行确认 CLI 能力、权限与工作副本。

需要离线检查时，使用已连接的 eda-master 工具，或通过 `python -B -X utf8 src/eda_ai.py local` 从标准输入提交工具名和参数。没有配置云端密钥也可以使用。不得读取、打印或上传本机密钥。

恢复进度只读 .eda-master/state.json 与 .eda-master/handoff.md，再按当前阶段读取 modules/ 下对应文件。不得从聊天记录推定用户授权、手册结论或验收状态。

可在仓库根目录运行 `python -B -X utf8 src/prompt_audit.py` 核对入口、规则和交接状态。
