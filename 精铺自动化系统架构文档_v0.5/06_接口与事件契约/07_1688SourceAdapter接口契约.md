# 1688SourceAdapter接口契约 v0.5

本文定义1688找货源模块与中枢系统的接口契约。

---

## 1. 模块定位

```text
中枢系统：提供商品方案、竞品图、标题、目标pcs数，记录最终货源方案。
1688SourceAdapter：负责以图搜图、解析1688页面、推荐变种组合、提取采购价与运费、辅助获取发货后尺寸重量。
```

找货源模块可以自动推荐，但MVP阶段关键字段仍需人工核验。

---

## 2. 中枢调用1688模块接口

### 2.1 健康检查

```http
GET /api/v1/health
```

---

### 2.2 创建找货源任务

```http
POST /api/v1/source-search-tasks
```

请求：

```json
{
  "source_search_task_id": "SST_20260610_0001",
  "plan_id": "PLAN_20260610_0001",
  "candidate_id": "CAN_20260610_0001",
  "site_code": "AU",
  "competitor_asin": "B0XXXXXXX",
  "competitor_title": "竞品标题",
  "competitor_main_image_url": "https://example.com/competitor.jpg",
  "competitor_bullet_points": ["五点1", "五点2"],
  "our_pcs_count": "1pc",
  "our_listing_price": 12.99,
  "source_preference": {
    "max_unit_price_cny": 5,
    "max_shipping_fee_10_sets_cny": 10
  }
}
```

返回：

```json
{
  "success": true,
  "data": {
    "source_search_task_id": "SST_20260610_0001",
    "status": "accepted"
  }
}
```

---

### 2.3 查询找货源任务

```http
GET /api/v1/source-search-tasks/{source_search_task_id}
```

返回：

```json
{
  "success": true,
  "data": {
    "source_search_task_id": "SST_20260610_0001",
    "status": "candidate_found",
    "candidate_count": 3
  }
}
```

---

## 3. 1688模块回写中枢接口

### 3.1 回写候选货源

```http
POST /api/v1/callbacks/1688/source-search-result
```

请求：

```json
{
  "source_search_task_id": "SST_20260610_0001",
  "plan_id": "PLAN_20260610_0001",
  "status": "candidate_found",
  "source_candidates": [
    {
      "source_1688_url": "https://detail.1688.com/...",
      "source_sku_name": "银色 1个装",
      "source_variant_selection": {
        "color": "silver",
        "pack": "1pc"
      },
      "source_product_image_url": "https://example.com/source.jpg",
      "source_unit_price_cny": 4.5,
      "source_total_price_10_sets_cny": 45,
      "shipping_fee_1_set_cny": 6,
      "shipping_fee_10_sets_cny": 8,
      "source_match_score": 0.88,
      "variant_match_score": 0.9,
      "data_confidence": "medium",
      "risk_notes": ["尺寸重量待客服确认"]
    }
  ],
  "callback_at": "2026-06-10T10:00:00+08:00"
}
```

中枢处理：

```text
1. 创建SourcePlan候选记录。
2. source_review_status = pending。
3. 商品决策台展示给人工核验。
```

---

### 3.2 回写客服询问结果

```http
POST /api/v1/callbacks/1688/package-info-result
```

请求：

```json
{
  "source_search_task_id": "SST_20260610_0001",
  "source_id": "SRC_20260610_0001",
  "status": "package_info_received",
  "verified_package_length_cm": 10,
  "verified_package_width_cm": 8,
  "verified_package_height_cm": 2,
  "verified_package_weight_g": 95,
  "shipping_fee_1_set_cny": 6,
  "shipping_fee_10_sets_cny": 8,
  "verification_source": "1688_customer_service",
  "raw_message": "客服回复原文，可选保存",
  "callback_at": "2026-06-10T10:15:00+08:00"
}
```

---

## 4. 中枢人工确认接口

### 4.1 人工确认货源

```http
POST /api/v1/source-plans/{source_id}/approve
```

请求：

```json
{
  "reviewer": "阿星",
  "confirmed_fields": [
    "source_1688_url",
    "source_variant_selection",
    "verified_package_length_cm",
    "verified_package_width_cm",
    "verified_package_height_cm",
    "verified_package_weight_g",
    "shipping_fee_1_set_cny",
    "shipping_fee_10_sets_cny"
  ],
  "reason": "人工确认链接、变种、尺寸重量、运费无误"
}
```

成功后触发：

```text
source_plan.approved
```

---

## 5. 找货源状态枚举

```text
accepted：任务已接收
searching：图搜/搜索中
candidate_found：找到候选货源
low_confidence：货源置信度低
package_info_pending：等待尺寸重量
package_info_received：已获取尺寸重量
manual_review_pending：待人工确认
approved：人工确认通过
rejected：人工驳回
failed：找货源失败
```

---

## 6. 人工必须核验字段

```text
1. source_1688_url：采购链接
2. source_sku_name：采购链接中的SKU名称
3. source_variant_selection：具体变种组合
4. source_product_image_url：采购图
5. verified_package_length_cm：发货后长
6. verified_package_width_cm：发货后宽
7. verified_package_height_cm：发货后高
8. verified_package_weight_g：发货后重量
9. shipping_fee_1_set_cny：单个/单套采购运费
10. shipping_fee_10_sets_cny：10个/10套采购运费
```

---

## 7. 错误码

| 错误码 | 含义 |
|---|---|
| `SOURCE_SEARCH_FAILED` | 找货源失败 |
| `SOURCE_LOW_CONFIDENCE` | 货源低置信度 |
| `SOURCE_VARIANT_MISSING` | 变种组合不明确 |
| `SOURCE_PACKAGE_SIZE_MISSING` | 发货后尺寸缺失 |
| `SOURCE_PACKAGE_WEIGHT_MISSING` | 发货后重量缺失 |
| `SOURCE_SHIPPING_FEE_MISSING` | 运费缺失 |
| `SOURCE_PRICE_ABNORMAL` | 采购价异常 |
