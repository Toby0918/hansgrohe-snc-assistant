# Detail 基础功能 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. User requested immediate basic implementation; execute inline, without further cost interviews.

**Goal:** 完成完整 Detail 文件留档、库存核对、显式历史比较及本地/自动导出入口，保留 Due List。

**Architecture:** Detail 独立模块负责结构验证、数值解析和可核验的结果文件；现有浏览器、Controller、CLI 和页面新增明确模式。待核实补货和成本逻辑不参与基础输出。

**Tech Stack:** Python 3.12、openpyxl、Playwright Node、原生 HTML。

**Spec:** docs/requirements/detail-basics-spec.md

## Task 1：文件到可核验结果

- [x] 在 tests/test_detail.py 为 process_detail_export(source, output, location='DE01', check_date=None, previous=None, expected_products=None) 写保留全部桶及直接核对库存的失败用例。
- [x] 实现 snc_assistant/detail.py，使用独立运行目录及原件副本，输出原始周表、指标明细、库存核对、变化记录、问题记录、处理记录，保存后读回验证。
- [x] 逐个增加异常产品隔离、范围/全量校验、跨快照同键比较的失败用例，再通过。

## Task 2：自动导出

- [x] 使用本地模拟 SAP iframe、带 title 的 span 控件和延迟 Excel 菜单验证定位，测试 BrowserSession.export_detail；真实超时原因仍待联调。
- [x] 将唯一受信任视图定位、菜单定位及下载落地用于 Detail；保持 Due List 测试，歧义和无菜单明确失败。

## Task 3：可使用入口

- [x] Controller/API 测试 Detail 自动与本地文件处理、输入失败后的可重试状态。
- [x] 新增 CLI --mode detail 与本地文件选择、上一份来源选择、目标地点/核对日期/预计总料号数。默认显示 Detail 模式，不破坏 Due List 请求兼容。
- [x] 更新页面与交互验证，结果解释不得把核对当成补货建议或全量真实验收。

## Task 4：交付验证

- [x] 实际历史 Detail 文件离线执行，核对来源哈希、产品数、全部时间桶及表格读回。
- [x] 全部 Python 测试、编译、Node 语法和 UI 模拟检查。
- [x] 以实现前 1fc4de8 为固定点进行 Standards/Spec 两轴审查，修复实质问题并复验，提交本次相关修改。

## Review Focus

德式千分位、Initial 跨快照、未知周日期、单料号冒充全量、没有菜单时无谓等待、失败结果可重试、未知费用不能显示为零。

## Execution ledger

Baseline: 14 tests passed, 0 skipped. Branch codex/detail-basics.

Ruling: 直接执行用户要求的基础版，不继续费用访谈或另加审批；待核实业务算法后置。工作在当前目录的新分支，避免搬动本地材料或改变用户工作目录。测试继续使用既有公开文件/浏览器/HTTP 边界。

Task 1–3 completed: 原始文件、库存核对、历史比较、浏览器与界面入口已实现。Task 4 completed: 历史样本 275 料号/53 桶/3025 指标行读回，比较自身为 0 变化；全套 25 测试通过，编译、Node 语法、模拟 UI 通过。审查原有 Standards 1 项、Spec 2 项均已复现、补回归、修复并独立复核，遗留 0。真实 SNC 联调仍未执行。来源材料和本轮前的未提交资料整理继续保留，没有推送或合并。
