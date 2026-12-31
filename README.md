# Hansgrohe SNC 周表与库存复核助手

[下载 Windows x64 业务试用包（v0.4.3）](https://github.com/Toby0918/hansgrohe-snc-assistant/releases/download/v0.4.3/SNC-Assistant-0.4.3-win-x64.zip) · [发布记录及校验值](https://github.com/Toby0918/hansgrohe-snc-assistant/releases/tag/v0.4.3)

在 Windows 本机核对 SNC 导出的 Excel，保留原件和处理记录。试用包内置 Python 3.15.3 正式版、文件选择组件和浏览器驱动。使用在线导出时需要本机 Microsoft Edge 和自己的 SNC 账号。

v0.4.3 在料号下方显示首个低库存周和补单建议。点「箱规匹配」查缺项，在「BLG 金额」里可比较两个月的余额、核对单价来源。详见[操作指南](docs/周表操作指南.md)。

## 业务员如何试用

1. 下载上方 v0.4.3 Windows x64 压缩包，完整解压到一个新的可写目录，双击 `Start.cmd`，保留启动窗口。GitHub 自动生成的 Source code 仅供开发使用。
2. 选择“导入周表”，先用一份已手工核对过的 .xlsx 验证结果。
3. 再用“从 SNC 自动导出”复测同一组查询条件。程序不修改计划收货、不创建业务单据。真实平台自动导出尚待现场验收，请保留人工核对流程。
4. 按 [业务试用说明](docs/业务试用说明.txt) 填写 [试用反馈表](docs/试用反馈表.txt)，通过内部渠道反馈。请勿将客户数据、登录信息或使用过的程序目录发到公开仓库。退出时在启动窗口按 Ctrl+C。

## 网页入口

- 导入一份 DE01 Detail / Grid 即可生成复核结果。自动按文件去重计数。核对日期可选，不裁剪原周次。点数字调整计划，刷新可恢复。
- BLG 金额使用寄售库存报告和单价，按所选周或月取期内最后一份快照。缺价单列。
- 历史 Due List 日期筛选保留在命令行。网页无需提供此文件。

## 技术资料

- [技术说明与部署指南](docs/技术说明与部署指南.md) 和 [周表操作指南](docs/周表操作指南.md)
- [发货清单需求规格](docs/requirements/发货清单需求规格.md) 和 [周表核对需求规格](docs/requirements/周表核对需求规格.md)
- [发货清单实施记录](docs/发货清单实施记录.md)、[发货清单验证记录](docs/发货清单验证记录.md) 和 [周表验证记录](docs/周表验证记录-2026-10-31.md)
- [业务术语](GLOSSARY.md) 和 [本版测试记录](docs/版本测试记录-v0.4.3.md)

开发环境与便携包分开。源码目录首次启动时使用 Python Install Manager 将 3.15.3 解压到 `.local/python-3.15.3`，不会复用旧版 `.venv`。构建和自动化测试命令见技术说明。业务数据、原始录像和登录配置均不随包分发。
