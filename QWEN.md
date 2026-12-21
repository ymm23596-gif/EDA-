# EDA 智绘大师

先读取 [AGENTS.md](AGENTS.md) 和 [模型接入指南](docs/模型接入.md)。以本次用户明确指定的工程和权限为准。仓库中的两块参考板、原作者的会话和 GitHub 记录只供参考。

需要离线检查时，使用已连接的 eda-master 工具，或通过 `python -B -X utf8 src/eda_ai.py local` 从标准输入提交工具名和参数。没有配置云端密钥也可以使用。不得读取、打印或上传本机密钥。

恢复进度只读 .eda-master/state.json 与 .eda-master/handoff.md，再按当前阶段读取 modules/ 下对应文件。不得从聊天记录推定用户授权、手册结论或验收状态。

可在仓库根目录运行 `python -B -X utf8 src/prompt_audit.py` 核对入口、规则和交接状态。
