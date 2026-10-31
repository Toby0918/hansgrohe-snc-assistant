# Hansgrohe SNC 周表与发货清单助手

2026-10-31 新增 Detail 基础入口：完整周表留档、库存风险核对和两份原始快照比较，支持本地文件或从 SNC 导出。使用方法及边界见 [Detail 基础版说明](docs/detail-basics.md)。成本比较与尚未确认的补货算法作为后续辅助功能。页面默认 Detail；以下历史 Due List 流程仍可在页面中选择使用。


在 Windows 上从 SNC 的 **Due List for Planned Receipts (SMI)** 清单导出表格，按 **Shipping Date** 的显示日期筛选，生成保留明细的 Excel 文件。

## 启动

需要 Windows、Microsoft Edge 和 Python 3.12。双击 `Start.cmd`。首次运行会在项目的 `.venv` 中安装 requirements.txt 指定的依赖；使用已安装的 Edge，无需另下载浏览器。保持启动窗口开启，关闭程序时在启动窗口按 Ctrl+C。

打开助手页面后，点击“打开 SNC 窗口”。在助手专用的 Edge 窗口中人工登录，进入计划收货到期清单，选择客户地点等条件并完成查询。回到助手页面选择起止发货日期与本地结果目录，点击“导出并生成清单”。

助手专用窗口使用本地独立浏览器资料目录，不会接管其他已打开的浏览器窗口。登录信息由该浏览器资料保存，程序不读取或记录密码。此目录及运行数据都在被 Git 忽略的 `.local` 内。

## 结果

每次运行创建独立的 `snc-日期时间-编号` 文件夹。`source` 中保留原始导出文件，`shipping-list.xlsx` 含“筛选清单”和“处理记录”两张表。结果保存后会重新打开检查工作表和行数。

筛选包含起止两天。同一天不同时刻的记录均保留，不转换时区，不用 ETA 推算。产品与地点代码保留前导零，同货号不同记录不合并，匹配记录保持源顺序。没有匹配时生成零行清单。

当前支持 .xlsx，单个文件至多 50 MB、解压后 128 MB、工作表至多 250000 行及 512 列。Shipping Date 必须唯一；支持真实 Excel 日期及明确的 `DD.MM.YYYY HH:mm:ss`、`DD.MM.YYYY`、ISO 日期/日期时间文本。空日期、歧义格式、多个清单或含公式的业务记录会明确报错，不生成部分成功结果。原始导出会保留供核查。

问题行超过 20 条时，页面列出前 20 条并给出完整 `problem-rows.txt` 的位置。复杂编号格式保留原始数值及 Excel 格式，避免转成文本时丢失显示的前导零。

本地助手仅绑定 127.0.0.1，接口检查访问来源和随机会话令牌。业务数据由本机处理；代码未配置外部 AI 服务。仅执行清单导出，不修改 SNC 数量或创建业务单据。

## 处理已有导出

可用离线入口检查既有 Due List 导出：

```powershell
.\.venv\Scripts\python.exe -m snc_assistant --source "C:\path\export.xlsx" --start 2026-10-26 --end 2026-10-26 --output "C:\path\results"
```

## 开发验证

```powershell
$env:TEMP = "$PWD\.local\test-temp"
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
.\.venv\Scripts\python.exe -m compileall -q snc_assistant tests
node --check snc_assistant/browser_driver.cjs
```

浏览器自动测试使用本地模拟清单页执行真实下载；它不等于真实 SNC 联调通过。无可用测试 Chromium 时先在开发环境运行 `python -m playwright install chromium`，实际使用仍调用 Edge。

界面合同检查使用明确模拟的 API，可运行以下命令；截图写入 `.local`，不代表真实业务数据：

```powershell
$driverPackage = .\.venv\Scripts\python.exe -c "import pathlib, playwright; print(pathlib.Path(playwright.__file__).parent / 'driver' / 'package')"
node tests/review_ui.cjs $driverPackage
```

2026-10-23 验证：14 项 Python 测试全部通过，0 失败、0 跳过，包括此前受 WinError 10013 限制的完整 HTTP 入口测试。界面检查、Python 编译与 Node 语法检查通过。浏览器下载及完整处理链使用本地模拟 SNC 清单页，尚不代表真实平台验收通过。

当天已实际启动本机助手、访问操作页面并打开助手专用 Edge 窗口。因操作者暂时无法登录，未执行真实 Due List 查询或导出，未生成真实业务结果，也未修改 SNC 数据。随后已关闭本次助手及专用浏览器，核实后台进程退出且本机服务停止监听。用户决定待能登录后继续真实 SNC 联调；详细验证记录见 [verification.md](docs/verification.md)。

需求及验收约定见 [mvp-spec.md](docs/requirements/mvp-spec.md)，录像核查见 [source-review.md](docs/requirements/source-review.md)。真实 SNC 页面控件和实际 Due List 导出需要登录后实测；布局不匹配时会停止并提示适配，而不会猜测点击其他业务操作。
