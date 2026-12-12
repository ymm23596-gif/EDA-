# EDA 智绘大师

面向使用嘉立创 EDA 专业版的硬件开发者。项目目标是把需求确认、原理图与 PCB 设计、工程读回检查和交付串成可复查的工作流程。开发者可以选择工程执行或边教边做模式，并在换会话时从上次交接处继续。

## 当前进度

已集成 00 主控和 [M01 启动与需求模块](modules/M01.md)。后续按用户提供的正文逐个开发工具模块。首个硬件案例留待以后启动，已保留 **L2 常规产品级、标准工程执行、A 入口**。当前状态见 [.eda-master/state.json](.eda-master/state.json) 和[交接备忘](.eda-master/handoff.md)。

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

| 启动检查 | 预期结果 | 首次运行记录 |
| --- | --- | --- |
| 两个 Agent 入口 | 两份主控的 SHA-256 一致，比较返回 `True` | 已通过，并与用户提供的原文核对 |
| 恢复现场 | 能解析状态文件，与交接备忘中的活动模块和严谨度一致 | 仅 00 主控常驻，L2 已确认，等待 M01 |
| EDA 桥接 | `doctor` 返回 `ok=true`、`value.connected=true`，并核对桥接版本 | CLI 已响应；首次复查仍为 `connected=false` |

## M01 的运行命令

本地工具使用 Python 3.8 或以上版本的标准库。以下命令均在仓库根目录运行。客户端未加入 PATH 时，可在 doctor 命令后用 `--client` 指定其可执行文件。

```powershell
python -B -X utf8 src/m01.py status
python -B -X utf8 src/m01.py doctor
python -B -X utf8 tests/case-01-m01-startup/run.py
```

status 返回当前阶段、首个案例设置、交接和黑名单。doctor 在桥接连通时返回 0，在成功探测到未连接时返回 2；客户端调用或解析失败时返回 1。M01 实测已与本机桥接连通，诊断会话已关闭。[环境实测记录](docs/报告/M01-启动模块集成.md)

个人知识保存在本仓库的本机忽略目录。用 `python src/m01.py knowledge add knowledge "条目内容"` 新增，`knowledge list knowledge` 列出，`knowledge edit knowledge 编号 "新内容"` 修改，`knowledge delete knowledge 编号` 删除。后三条均接在 `python src/m01.py` 后。分类可选 `knowledge`（知识）、`dna`（设计偏好）、`blacklist`（新增黑名单）。

[案例 01](tests/case-01-m01-startup/输入说明.md) 的预期结果为成功恢复交接、读取主控黑名单、三类条目增删改查通过，跨类别操作和空文本被拒绝。案例在独立数据上运行。[目标验收表](docs/验收表.md)

## 工程文件

模块指令位于 `modules/`，实现脚本位于 `src/`，原生工程位于 `projects/`，经用户选择的导出物位于 `exports/`。各模块的完成报告保存在 `docs/报告/`。

## 演示视频

[拍摄脚本与素材清单](docs/视频脚本.md)随真实案例完善。发布链接由用户录制并发布后回填。

#嘉立创EDA AI生态热身赛
