# EDA 智绘大师

面向使用嘉立创 EDA 专业版的硬件开发者。项目目标是把需求确认、原理图与 PCB 设计、工程读回检查和交付串成可复查的工作流程。开发者可以选择工程执行或边教边做模式，并在换会话时从上次交接处继续。

## 当前进度

已建立第 00 号主控和仓库骨架。用户已为首个硬件工程选择 **L2 常规产品级**。M01～M17 和 S1～S13 的文件位置已预留，用户将逐个提供正文。当前阶段、接力条件与探测记录见 [.eda-master/state.json](.eda-master/state.json) 和[交接备忘](.eda-master/handoff.md)。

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

参赛功能测试案例将在立项目标确认后逐个加入 `tests/`，随案例提供输入、运行命令、预期结果和实际输出。上述启动检查单独记录。进度见[目标验收表](docs/验收表.md)。

## 工程文件

模块指令位于 `modules/`，实现脚本位于 `src/`，原生工程位于 `projects/`，经用户选择的导出物位于 `exports/`。各模块的完成报告保存在 `docs/报告/`。

## 演示视频

[拍摄脚本与素材清单](docs/视频脚本.md)随真实案例完善。发布链接由用户录制并发布后回填。

#嘉立创EDA AI生态热身赛
