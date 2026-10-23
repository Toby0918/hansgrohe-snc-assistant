# Hansgrohe SNC

本项目涉及 Hansgrohe SNC 平台中的补货计划及清单操作。以下术语以提供的操作录像中可见的系统名称为准。

## Language

**SNC 平台**：
录像中以 `SNC - SAP NetWeaver Portal` 为浏览器标题、提供补货计划及相关清单的现有业务平台。
_Avoid_: 本项目自建业务系统

**SNC 操作助手**：
辅助操作者完成现有 SNC 平台业务操作的工具，是用户已确认的本项目产品目标。
_Avoid_: 独立订单管理系统、SNC 替代系统

**补货详情（Min/Max Replenishment Details）**：
按产品、客户地点和时间段展示需求、收货计划及库存指标的 SNC 业务视图。
_Avoid_: 采购订单创建页、实际发运确认页

**产品（Product）**：
SNC 业务记录中以产品代码识别的物料或商品。
_Avoid_: 产品数量、行号

**客户地点（Customer Location）**：
补货计划及清单中标识客户地点的业务维度，录像中的示例为 `DE01`。
_Avoid_: 客户名称、发货地点

**发货地点（Ship-From Location）**：
SNC 清单中标识供货发出地点的业务维度，与客户地点分别记录。
_Avoid_: 客户地点

**计划收货（Planned Receipts）**：
补货详情中按产品、客户地点和时间段展示的计划收货数量指标，录像中出现了对该行数量的编辑。
_Avoid_: 采购订单、已确认发运、在途数量

**计划收货维护**：
对 Planned Receipts 数量进行录入或调整的共同系统动作；来源所称“下单”和“发货操作”的业务区别仍待确认。
_Avoid_: 已完成采购下单、已确认实际发货

**预计库存（Projected Stock）**：
补货详情中按时间段展示的预计库存指标，与需求、计划收货及在途数量分别列示。
_Avoid_: 实际盘点库存、计划收货

**计划收货到期清单（Due List for Planned Receipts (SMI)）**：
SNC 中列示计划收货记录的清单视图，录像展示了从该视图导出表格。
_Avoid_: 实际已发货记录、ASN 清单

**发货日期（Shipping Date）**：
导出清单中名为 `Shipping Date` 的日期字段，与预计到货日期分别记录。
_Avoid_: 到货日期、Delivery Date (ETA)

**预计到货日期（Delivery Date (ETA)）**：
导出清单中名为 `Delivery Date (ETA)` 的日期字段，与发货日期分别记录。
_Avoid_: 发货日期、Shipping Date

**筛选发货清单**：
从 SNC 导出的计划收货记录中，按操作者指定的发货日期范围选出的明细集合；它不表示这些货物已经实际发运。
_Avoid_: 实际发运确认、已发货记录
