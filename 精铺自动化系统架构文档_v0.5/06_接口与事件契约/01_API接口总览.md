# API接口总览 v0.5

本文是中枢系统HTTP接口的全局索引。模块文档里只写接口摘要，完整路径、调用方、状态影响以本文为准。

基础路径：

```text
/api/v1
```

统一响应、鉴权、幂等规范见：`04_接口设计规范.md`。

---

## 1. 健康检查

| 接口 | 方法 | 用途 |
|---|---|---|
| `/health` | GET | 中枢系统健康检查 |

---

## 2. 批次与候选品

| 接口 | 方法 | 用途 | 调用方 | 说明 |
|---|---|---|---|---|
| `/batches` | POST | 创建批次 | 前端 | 输入站点、店铺、品牌、负责人、选品指标 |
| `/batches` | GET | 查询批次列表 | 前端 | 支持站点、负责人筛选 |
| `/batches/{batch_id}` | GET | 查询批次详情 | 前端 | 返回批次配置与统计 |
| `/batches/{batch_id}/seller-sprite-collection-tasks` | POST | 创建卖家精灵采集任务 | 前端/后台 | 异步任务 |
| `/seller-sprite/collection-tasks/{task_id}` | GET | 查询采集任务状态 | 前端/调度器 | 返回queued/running/success/failed |
| `/candidates` | GET | 查询候选品列表 | 前端 | 支持batch_id筛选 |
| `/candidates/{candidate_id}` | GET | 查询候选品详情 | 前端/下游模块 | 返回竞品基础字段 |
| `/candidates/import` | POST | 手动导入候选品 | 前端 | MVP兜底入口 |

---

## 3. AI筛选与商品方案

| 接口 | 方法 | 用途 | 调用方 | 说明 |
|---|---|---|---|---|
| `/candidates/{candidate_id}/generate-plans` | POST | 为候选品生成商品方案 | 前端/后台 | 调用AIPlanAdapter |
| `/batches/{batch_id}/generate-plans` | POST | 批量生成方案 | 前端 | 异步任务 |
| `/product-plans` | GET | 查询商品方案列表 | 决策台 | 支持状态/标签/异常筛选 |
| `/product-plans/{plan_id}` | GET | 查询商品方案详情 | 决策台 | 返回候选品、货源、利润、上架、采购聚合信息 |
| `/product-plans/{plan_id}` | PATCH | 修改允许编辑字段 | 前端 | 不允许直接修改状态 |
| `/product-plans/{plan_id}/regenerate` | POST | 重新生成方案 | 前端 | 创建新版本或新方案 |

---

## 4. 合规/IP预筛

| 接口 | 方法 | 用途 | 调用方 | 说明 |
|---|---|---|---|---|
| `/product-plans/{plan_id}/risk-check` | POST | 执行合规/IP预筛 | 前端/后台 | 写入RiskCheck结果 |
| `/risk-checks/{risk_check_id}` | GET | 查询风险预筛详情 | 前端 | 返回risk_tags与risk_reason |
| `/product-plans/{plan_id}/risk-review` | POST | 人工风险审核 | 前端 | approved/rejected |

---

## 5. 1688找货源

| 接口 | 方法 | 用途 | 调用方 | 说明 |
|---|---|---|---|---|
| `/product-plans/{plan_id}/source-search-tasks` | POST | 创建找货源任务 | 前端/后台 | 调用1688SourceAdapter |
| `/source-search-tasks/{task_id}` | GET | 查询找货源任务 | 前端 | 返回候选货源状态 |
| `/product-plans/{plan_id}/source-plans` | POST | 手动新增货源方案 | 前端 | MVP兜底入口 |
| `/source-plans/{source_id}` | GET | 查询货源方案详情 | 前端/利润模块 | 返回采购价、尺寸、重量、运费 |
| `/source-plans/{source_id}` | PATCH | 修改货源字段 | 前端 | 修改后写AuditLog |
| `/source-plans/{source_id}/package-info` | PATCH | 更新发货后尺寸重量与运费 | 前端/1688模块 | 可触发利润重算 |
| `/source-plans/{source_id}/approve` | POST | 人工确认货源 | 前端 | 触发source_plan.approved |
| `/source-plans/{source_id}/reject` | POST | 驳回货源 | 前端 | 进入货源异常池 |

---

## 6. 利润计算

| 接口 | 方法 | 用途 | 调用方 | 说明 |
|---|---|---|---|---|
| `/source-plans/{source_id}/calculate-profit` | POST | 根据货源计算利润 | 前端/事件消费者 | 创建ProfitCheck |
| `/profit-checks/{profit_check_id}` | GET | 查询利润测算明细 | 前端 | 返回费用明细 |
| `/profit-checks/{profit_check_id}/recalculate` | POST | 重新计算利润 | 前端 | 人工改字段后使用 |

---

## 7. 商品决策台

| 接口 | 方法 | 用途 | 调用方 | 说明 |
|---|---|---|---|---|
| `/decision-board/product-plans` | GET | 决策台列表 | 前端 | 聚合候选品、方案、货源、利润、风险、上架、采购状态 |
| `/decision-board/product-plans/{plan_id}` | GET | 决策台详情 | 前端 | 用于单品审核 |
| `/product-plans/{plan_id}/fields` | PATCH | 修改允许编辑字段 | 前端 | 写AuditLog，必要时触发重算 |
| `/product-plans/{plan_id}/manual-approve` | POST | 人工通过商品方案 | 前端 | 创建ReviewRecord |
| `/product-plans/{plan_id}/manual-reject` | POST | 人工排除商品方案 | 前端 | 创建ReviewRecord |
| `/product-plans/{plan_id}/manual-override` | POST | 人工强制放行 | 前端 | 必须填写原因 |

---

## 8. UPC池

| 接口 | 方法 | 用途 | 调用方 | 说明 |
|---|---|---|---|---|
| `/upc-pool/import` | POST | 导入UPC | 管理员 | 批量导入 |
| `/upc-pool` | GET | 查询UPC列表 | 管理员 | 支持状态筛选 |
| `/upc-pool/available-count` | GET | 查询可用数量 | YMX/前端 | 上架前检查 |
| `/listing-tasks/{listing_task_id}/reserve-upc` | POST | 预占UPC | YMX上架模块 | 上架前调用 |
| `/listing-tasks/{listing_task_id}/lock-upc` | POST | 锁定UPC | YMX上架模块 | 上架成功后调用 |
| `/listing-tasks/{listing_task_id}/release-upc` | POST | 释放UPC | 管理员/YMX模块 | 上架失败或取消 |

---

## 9. YMX上架

| 接口 | 方法 | 用途 | 调用方 | 说明 |
|---|---|---|---|---|
| `/product-plans/{plan_id}/send-to-ymx` | POST | 创建上架任务并推送YMX | 决策台 | 分配UPC，创建ListingTask |
| `/listing-tasks/{listing_task_id}` | GET | 查询上架任务 | 前端/YMX | 返回任务状态 |
| `/listing-tasks/{listing_task_id}/image-review` | POST | 图片一致性审核 | 前端 | approved/rejected |
| `/listing-tasks/{listing_task_id}/submit-listing` | POST | 执行上架 | 前端/YMX | 图片审核通过后 |
| `/callbacks/ymx/listing-materials` | POST | YMX回写文案图片 | YMXAdapter | 中枢接收 |
| `/callbacks/ymx/listing-status` | POST | YMX回写上架状态 | YMXAdapter | 成功后进入采购池 |
| `/ymx/tasks/pending` | GET | 拉任务模式：YMX获取待处理任务 | YMX插件 | 可选模式 |
| `/ymx/tasks/{listing_task_id}/claim` | POST | 拉任务模式：领取任务 | YMX插件 | 防重复领取 |
| `/ymx/tasks/{listing_task_id}/result` | POST | 拉任务模式：回写结果 | YMX插件 | 与callback等价 |

---

## 10. 领星采购与降价队列

| 接口 | 方法 | 用途 | 调用方 | 说明 |
|---|---|---|---|---|
| `/listing-tasks/{listing_task_id}/create-purchase-task` | POST | 上架成功后创建采购任务 | 决策台/后台 | 仅listing_success可用 |
| `/purchase-tasks/{purchase_task_id}` | GET | 查询采购任务 | 前端/采购模块 | 返回建档、采购、降价状态 |
| `/purchase-tasks/{purchase_task_id}/archive` | POST | 领星建档/生成计划 | 采购模块 | 调用LingxingAdapter |
| `/purchase-tasks/{purchase_task_id}/submit` | POST | 提交采购/请款 | 采购模块/人工 | 自动或人工 |
| `/purchase-tasks/{purchase_task_id}/cancel` | POST | 取消采购并同步领星 | 人工 | 后续实现同步 |
| `/purchase-tasks/{purchase_task_id}/price-negotiation/start` | POST | 进入降价队列 | 采购模块 | 运费>10 |
| `/price-negotiation-tasks/{task_id}/refresh` | POST | 刷新供应商价格 | 降价队列 | 最多4次 |
| `/price-negotiation-tasks/{task_id}/force-submit` | POST | 人工强制下单 | 人工 | 必须填写原因 |
| `/callbacks/lingxing/purchase-status` | POST | 领星采购状态回写 | LingxingAdapter | 更新PurchaseTask |

---

## 11. 异常、审核、日志

| 接口 | 方法 | 用途 | 调用方 | 说明 |
|---|---|---|---|---|
| `/exceptions` | GET | 查询异常池 | 前端 | 支持异常类型/状态筛选 |
| `/exceptions/{exception_id}` | GET | 查询异常详情 | 前端 | 查看关联对象 |
| `/exceptions/{exception_id}/resolve` | POST | 关闭异常 | 人工 | 写AuditLog |
| `/exceptions/{exception_id}/reopen` | POST | 重开异常 | 人工 | 写AuditLog |
| `/reviews` | POST | 创建人工审核记录 | 动作接口/前端 | 一般由动作接口内部创建 |
| `/audit-logs` | GET | 查询操作日志 | 管理员/前端 | 支持对象ID筛选 |

---

## 12. 关键请求示例

### 12.1 人工确认货源

```http
POST /api/v1/source-plans/SRC_001/approve
```

```json
{
  "reviewer": "阿星",
  "reason": "人工确认采购链接、变种、尺寸重量、运费无误"
}
```

成功后触发：

```text
source_plan.approved
```

### 12.2 计算利润

```http
POST /api/v1/source-plans/SRC_001/calculate-profit
```

```json
{
  "trigger": "source_plan_approved"
}
```

### 12.3 推送YMX

```http
POST /api/v1/product-plans/PLAN_001/send-to-ymx
```

```json
{
  "operator": "阿星",
  "mode": "push"
}
```

### 12.4 YMX回写上架成功

```http
POST /api/v1/callbacks/ymx/listing-status
```

```json
{
  "listing_task_id": "LIST_001",
  "ymx_task_id": "YMX_001",
  "status": "listed_success",
  "amazon_asin": "B0XXXXXXX",
  "error_code": null,
  "error_message": null
}
```
