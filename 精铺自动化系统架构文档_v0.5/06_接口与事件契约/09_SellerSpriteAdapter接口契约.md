# SellerSpriteAdapter接口契约 v0.5

本文定义卖家精灵数据采集适配器与中枢系统的接口契约。

---

## 1. 模块定位

```text
中枢系统：创建批次，保存候选品。
SellerSpriteAdapter：根据选品指标从卖家精灵选产品页面采集候选品数据，并写回中枢。
```

MVP阶段如果卖家精灵接口不稳定，可以先通过脚本、半自动导入、CSV导入实现，只要写入Candidate字段即可。

---

## 2. 创建采集任务

```http
POST /api/v1/batches/{batch_id}/seller-sprite-collection-tasks
```

请求：

```json
{
  "site_code": "US",
  "target_site_code": "AU",
  "selection_criteria": {
    "bsr_growth_rate_min": 0.2,
    "price_range": [8, 25],
    "other_filters": {}
  },
  "limit": 100
}
```

返回：

```json
{
  "success": true,
  "data": {
    "collection_task_id": "SS_20260610_0001",
    "status": "queued"
  }
}
```

---

## 3. 回写候选品

```http
POST /api/v1/callbacks/seller-sprite/candidates-collected
```

请求：

```json
{
  "collection_task_id": "SS_20260610_0001",
  "batch_id": "BAT_20260610_AU_001",
  "status": "success",
  "items": [
    {
      "competitor_asin": "B0XXXXXXX",
      "competitor_asin_url": "https://www.amazon.com/dp/B0XXXXXXX",
      "competitor_title": "竞品标题",
      "competitor_main_image_url": "https://example.com/main.jpg",
      "competitor_brand": "BrandX",
      "competitor_bsr_rank": 12345,
      "competitor_bsr_growth_value": 100,
      "competitor_bsr_growth_rate": 0.25,
      "competitor_category_tree": "Home > Kitchen",
      "competitor_price": 12.99,
      "competitor_bullet_points": ["五点1", "五点2"],
      "competitor_pcs_count": "2pcs"
    }
  ]
}
```

中枢处理：

```text
1. 为每条item生成candidate_id。
2. 写入Candidate。
3. 触发candidates.collected事件。
```

---

## 4. 查询采集任务状态

```http
GET /api/v1/seller-sprite/collection-tasks/{collection_task_id}
```

---

## 5. 采集状态枚举

```text
queued：排队中
running：采集中
success：采集成功
partial_success：部分成功
failed：采集失败
cancelled：取消
```

---

## 6. 错误码

| 错误码 | 含义 |
|---|---|
| `SELLER_SPRITE_AUTH_FAILED` | 卖家精灵登录/认证失败 |
| `SELLER_SPRITE_QUERY_FAILED` | 查询失败 |
| `SELLER_SPRITE_RATE_LIMITED` | 访问频率受限 |
| `CANDIDATE_REQUIRED_FIELD_MISSING` | 候选品关键字段缺失 |
