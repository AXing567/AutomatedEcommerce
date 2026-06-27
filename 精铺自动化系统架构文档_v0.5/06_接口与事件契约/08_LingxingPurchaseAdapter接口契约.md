# LingxingPurchaseAdapter接口契约 v0.5

本文定义领星一键采购插件与中枢系统的接口契约。

---

## 1. 模块定位

```text
中枢系统：决定哪些已上架商品可以采购，记录采购状态和异常。
LingxingPurchaseAdapter：负责调用领星插件能力，完成建档、生成计划、生成采购单、刷新价格、提交采购、取消采购。
```

采购是花钱动作，必须严格受状态机和自动采购准入条件控制。

---

## 2. 采购前置规则

```text
1. 商品必须先上架成功，listing_status = success。
2. 初期采购数量默认10个。
3. 运费 < 10 且满足自动采购准入条件，允许自动采购。
4. 运费 > 10 进入降价队列。
5. 运费 > 10 但利润极高时，允许人工放行，必须填写原因。
```

---

## 3. 中枢调用领星适配器接口

### 3.1 健康检查

```http
GET /api/v1/health
```

---

### 3.2 创建建档/采购计划任务

```http
POST /api/v1/purchase-archive-tasks
```

请求：

```json
{
  "purchase_task_id": "PUR_20260610_0001",
  "listing_task_id": "LIST_20260610_0001",
  "plan_id": "PLAN_20260610_0001",
  "source_id": "SRC_20260610_0001",
  "site_code": "AU",
  "store_name": "店铺A",
  "owner_name": "阿星",
  "sku_final": "AX-Drain-Filter-Silver-1pc",
  "product_name_final": "阿星-水槽过滤器-银色-1pc",
  "upc_code": "123456789012",
  "listing_asin": "B0YYYYYYY",
  "source_1688_url": "https://detail.1688.com/...",
  "source_sku_name": "银色 1个装",
  "source_variant_selection": {
    "color": "silver",
    "pack": "1pc"
  },
  "purchase_quantity": 10,
  "source_unit_price_cny": 4.5,
  "shipping_fee_10_sets_cny": 8,
  "purchase_account": "Alex",
  "receive_address": "林亚",
  "warehouse_name": "本地仓新"
}
```

返回：

```json
{
  "success": true,
  "data": {
    "lingxing_task_id": "LX_20260610_0001",
    "purchase_task_id": "PUR_20260610_0001",
    "status": "archive_task_accepted"
  }
}
```

---

### 3.3 生成采购单

```http
POST /api/v1/purchase-orders
```

请求：

```json
{
  "purchase_task_ids": ["PUR_20260610_0001"],
  "merge_by_supplier": true
}
```

返回：

```json
{
  "success": true,
  "data": {
    "purchase_order_id": "PO_20260610_0001",
    "status": "purchase_order_created"
  }
}
```

---

### 3.4 刷新供应商价格/运费

```http
POST /api/v1/purchase-orders/{purchase_order_id}/refresh-supplier-price
```

返回：

```json
{
  "success": true,
  "data": {
    "purchase_order_id": "PO_20260610_0001",
    "refresh_count": 2,
    "current_shipping_fee_cny": 8,
    "status": "price_refreshed"
  }
}
```

---

### 3.5 提交采购/请款

```http
POST /api/v1/purchase-orders/{purchase_order_id}/submit
```

请求：

```json
{
  "operator": "system",
  "manual_override": false,
  "manual_override_reason": null
}
```

人工强制提交示例：

```json
{
  "operator": "阿星",
  "manual_override": true,
  "manual_override_reason": "利润较高，运费虽超过10但允许测试"
}
```

---

### 3.6 取消采购

```http
POST /api/v1/purchase-orders/{purchase_order_id}/cancel
```

请求：

```json
{
  "operator": "阿星",
  "reason": "买错规格，取消采购"
}
```

中枢要求：取消采购后续需要同步领星。若同步失败，进入采购取消同步失败池。

---

## 4. 领星适配器回调中枢接口

### 4.1 回写采购状态

```http
POST /api/v1/callbacks/lingxing/purchase-status
```

请求：

```json
{
  "purchase_task_id": "PUR_20260610_0001",
  "lingxing_task_id": "LX_20260610_0001",
  "purchase_order_id": "PO_20260610_0001",
  "status": "purchase_submitted",
  "current_unit_price_cny": 4.5,
  "current_shipping_fee_cny": 8,
  "error_code": null,
  "error_message": null,
  "callback_at": "2026-06-10T10:30:00+08:00"
}
```

失败示例：

```json
{
  "purchase_task_id": "PUR_20260610_0001",
  "lingxing_task_id": "LX_20260610_0001",
  "purchase_order_id": null,
  "status": "purchase_failed",
  "error_code": "PURCHASE_ORDER_CREATE_FAILED",
  "error_message": "领星生成采购单失败"
}
```

---

## 5. 采购状态枚举

```text
created：采购任务已创建
archive_task_accepted：建档任务已接收
archived：领星建档完成
plan_created：采购计划已创建
purchase_order_created：采购单已创建
price_negotiating：降价中
purchase_submitted：已提交采购
payment_requested：已请款
purchase_success：采购成功
purchase_failed：采购失败
cancel_requested：取消中
cancelled：已取消
cancel_sync_failed：取消同步领星失败
```

---

## 6. 降价队列规则

```text
1. shipping_fee_10_sets_cny <= 10：可直接提交采购，前提是auto_purchase_allowed=true。
2. shipping_fee_10_sets_cny > 10：进入降价队列。
3. 降价刷新最多4次。
4. 降价等待最长4小时。
5. 降价失败后进入降价失败池，人工判断。
```

---

## 7. 错误码

| 错误码 | 含义 |
|---|---|
| `LISTING_NOT_SUCCESS` | 商品未上架成功，禁止采购 |
| `AUTO_PURCHASE_NOT_ALLOWED` | 不满足自动采购准入 |
| `PURCHASE_ARCHIVE_FAILED` | 建档失败 |
| `PURCHASE_ORDER_CREATE_FAILED` | 采购单创建失败 |
| `PURCHASE_SUBMIT_FAILED` | 提交采购失败 |
| `PURCHASE_CANCEL_SYNC_FAILED` | 取消同步失败 |
| `SHIPPING_FEE_TOO_HIGH` | 运费超过10 |
| `MANUAL_OVERRIDE_REASON_REQUIRED` | 人工强制提交缺少原因 |
