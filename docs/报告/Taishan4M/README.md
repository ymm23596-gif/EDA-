# 泰山派 4M · 工程复刻与工具中期检验

本轮从[立创开发板官方文档](https://wiki.lckfb.com/zh-hans/tspi-4-rk3588/open-source-hardware/)定位[立创开发板发布的设计](https://oshwhub.com/li-chuang-kai-fa-ban/project_milnigbx)。原项目标注 CC BY-NC-SA 4.0。仅将通用工具、合成案例及验证摘要纳入此仓库。原始设计、设计衍生文件和截图保存在本机。

## 本地复刻

通过嘉立创 EDA 专业版获取公开工程包，检查归档完整性及工程名称。使用[离线本地路径导入](https://prodocs.lceda.cn/cn/api/reference/pro-api.isys_filemanagerimportprojectsavetoofflineclient.html)在独立目录生成原生工程并重新打开。保留原图页、板卡关联和规则。此方法验证既有工程接手与复刻，不能据此认定工具已能从需求独立设计同等复杂度的主板。

## 工具改动

- [案例 122](../../../tests/case-122-large-board/run.py)模拟大工程延迟返回及中途切换，检查逐脚网络的分组变化。按原始网名逐脚比较，仅在列举近似拼写时忽略大小写。分组差异表示数据需核查，不能直接判定实板通断。
- [案例 123](../../../tests/case-123-preview-recovery/run.py)检查预览图透明、单色、损坏、重复及缺页。画布就绪和图像可用分别判定。重取只处理待核页，保留每次结果。通过预览检查仍需人工确认图纸内容。
- [打开联查导航](全体系导航.html)可生成定向复查命令。核对副本时，把单独一套工程放入仓库的 `.local` 子目录，按实际文件名替换下方参数。输出必须指定不存在的新目录。

```sh
python -B src/client_audit.py .local/sample/board.eprj3 --report .local/check-01 --previews
```

此命令需要本机专业版、支持的桥接 API 和 Pillow。预览为本地状态参考。复核结果中保留工程问题时退出码为 2。客户端异常时退出码为 1。
