# YMXAdapter接口契约 v0.5

本文定义YMX模块与中枢系统之间的接口契约。YMX内部如何实现可以独立演进，但必须按本契约接收任务、处理任务、回写结果。

---

## 1. 角色定位

```text
中枢系统：负责商品状态、字段、审核、UPC、异常池，是状态源头。
YMXAdapter：负责生成文案、图片，并执行上架动作，是执行模块。
```

YMX不直接修改中枢数据库，只通过API或回调写回结果。

---

## 2. 两种接入模式

### 2.1 模式A：中枢主动调用YMX本地服务

适合宇哥将YMX包装成一个本地HTTP服务。

```text
中枢系统 → YMX本地服务 → 执行任务 → 回调中枢
```

示例：

```text
YMX服务地址：http://192.168.1.35:8001
```

### 2.2 模式B：YMX主动从中枢拉任务

适合YMX是浏览器插件，不方便被局域网主动调用。

```text
YMX插件 → 中枢领取任务 → 执行任务 → 回写结果
```

两种模式二选一即可。MVP阶段可先选最容易实现的一种。

---

## 3. 中枢调用YMX服务接口：模式A

### 3.1 健康检查

```http
GET /api/v1/health
```

返回：

```json
{
  "success": true,
  "data": {
    "service": "ymx-adapter",
    "status": "ok",
    "version": "0.1.0",
    "worker_id": "YMX-PC-001"
  }
}
```

---

### 3.2 创建YMX上架任务

```http
POST /api/v1/listing-tasks
```

请求：

```json
{
  "listing_task_id": "LIST_20260610_0001",
  "plan_id": "PLAN_20260610_0001",
  "source_id": "SRC_20260610_0001",
  "site_code": "AU",
  "store_name": "店铺A",
  "brand_name": "品牌A",
  "sku_final": "AX-Drain-Filter-Silver-1pc",
  "product_name_final": "阿星-水槽过滤器-银色-1pc",
  "upc_code": "123456789012",
  "our_listing_price": 12.99,
  "competitor_asin": "B0XXXXXXX",
  "competitor_title": "竞品标题",
  "competitor_main_image_url": "https://example.com/competitor.jpg",
  "source_1688_url": "https://detail.1688.com/...",
  "source_product_image_url": "https://example.com/source.jpg",
  "source_sku_name": "银色 1个装",
  "source_variant_selection": {
    "color": "silver",
    "pack": "1pc"
  },
  "verified_package_length_cm": 10,
  "verified_package_width_cm": 8,
  "verified_package_height_cm": 2,
  "verified_package_weight_g": 95
}
```

返回：

```json
{
  "success": true,
  "data": {
    "ymx_task_id": "YMX_20260610_0001",
    "listing_task_id": "LIST_20260610_0001",
    "status": "accepted"
  }
}
```

幂等规则：同一个 `listing_task_id` 重复提交，YMX必须返回已有任务，不得重复创建上架任务。

---

### 3.3 查询YMX任务状态

```http
GET /api/v1/listing-tasks/{ymx_task_id}
```

返回：

```json
{
  "success": true,
  "data": {
    "ymx_task_id": "YMX_20260610_0001",
    "listing_task_id": "LIST_20260610_0001",
    "status": "material_generated",
    "updated_at": "2026-06-10T10:00:00+08:00"
  }
}
```

---

### 3.4 执行上架

```http
POST /api/v1/listing-tasks/{ymx_task_id}/submit-listing
```

前置条件：

```text
1. 中枢已完成人工图片审核。
2. image_review_status = approved。
3. UPC已预占。
```

请求：

```json
{
  "listing_task_id": "LIST_20260610_0001",
  "operator": "阿星"
}
```

返回：

```json
{
  "success": true,
  "data": {
    "ymx_task_id": "YMX_20260610_0001",
    "status": "listing_pending"
  }
}
```

---

## 4. YMX回调中枢接口

以下接口由中枢系统提供，YMX处理完成后调用。

### 4.1 回写文案与图片

```http
POST /api/v1/callbacks/ymx/listing-materials
```

请求：

```json
{
  "listing_task_id": "LIST_20260610_0001",
  "ymx_task_id": "YMX_20260610_0001",
  "status": "material_generated",
  "listing_title": "生成后的标题",
  "listing_bullet_points": ["五点1", "五点2", "五点3", "五点4", "五点5"],
  "listing_description": "详情描述",
  "listing_search_terms": "搜索词",
  "listing_image_urls": [
    "https://example.com/img1.jpg",
    "https://example.com/img2.jpg"
  ],
  "callback_at": "2026-06-10T10:00:00+08:00"
}
```

中枢处理：

```text
1. 写入ListingTask文案与图片字段。
2. listing_task_status = image_review_pending。
3. 商品决策台显示AI图、采购图、竞品图供人工审核。
```

---

### 4.2 回写上架状态

```http
POST /api/v1/callbacks/ymx/listing-status
```

成功请求：

```json
{
  "listing_task_id": "LIST_20260610_0001",
  "ymx_task_id": "YMX_20260610_0001",
  "status": "listed_success",
  "amazon_asin": "B0YYYYYYY",
  "error_code": null,
  "error_message": null,
  "callback_at": "2026-06-10T10:30:00+08:00"
}
```

失败请求：

```json
{
  "listing_task_id": "LIST_20260610_0001",
  "ymx_task_id": "YMX_20260610_0001",
  "status": "listed_failed",
  "amazon_asin": null,
  "error_code": "AMAZON_CATEGORY_REQUIRED",
  "error_message": "亚马逊要求人工选择分类",
  "callback_at": "2026-06-10T10:30:00+08:00"
}
```

中枢处理：

```text
成功：
1. ListingTask.listing_status = success。
2. 写入listing_asin。
3. UPC reserved → locked。
4. ProductPlan进入listing_success。
5. 触发采购任务创建条件。

失败：
1. ListingTask.listing_status = failed。
2. 创建上架失败异常。
3. 保留UPC释放或重试选择。
```

---

## 5. 拉任务模式接口：模式B

### 5.1 获取待处理任务

```http
GET /api/v1/ymx/tasks/pending?worker_id=YMX-PC-001&limit=5
```

返回：

```json
{
  "success": true,
  "data": {
    "items": [
      {
        "listing_task_id": "LIST_20260610_0001",
        "task_type": "generate_materials",
        "payload": {}
      }
    ]
  }
}
```

### 5.2 领取任务

```http
POST /api/v1/ymx/tasks/{listing_task_id}/claim
```

请求：

```json
{
  "worker_id": "YMX-PC-001"
}
```

### 5.3 回写任务结果

```http
POST /api/v1/ymx/tasks/{listing_task_id}/result
```

请求体与 `callbacks/ymx/listing-materials` 或 `callbacks/ymx/listing-status` 保持一致。

---

## 6. YMX状态枚举

```text
accepted：任务已接收
running：执行中
material_generated：文案图片已生成
image_review_pending：等待中枢人工审核图片
listing_pending：上架执行中
listed_success：上架成功
listed_failed：上架失败
cancelled：任务取消
```

---

## 7. YMX错误码

| 错误码 | 含义 |
|---|---|
| `YMX_TASK_CREATE_FAILED` | 任务创建失败 |
| `YMX_MATERIAL_GENERATION_FAILED` | 文案图片生成失败 |
| `IMAGE_GENERATION_FAILED` | 图片生成失败 |
| `AMAZON_CATEGORY_REQUIRED` | 亚马逊要求选择分类 |
| `UPC_INVALID` | UPC不可用 |
| `AMAZON_UPLOAD_FAILED` | 上传亚马逊失败 |
| `LISTING_STATUS_UNKNOWN` | 上架状态无法确认 |

---

## 8. 给YMX开发者的最小实现要求

MVP阶段，YMX至少实现：

```text
1. 能接收listing_task_id和商品字段。
2. 能回写标题、五点、描述、搜索词、图片链接。
3. 能在图片审核通过后执行上架。
4. 能回写上架成功后的ASIN。
5. 能回写失败错误码和错误原因。
6. 同一个listing_task_id重复提交不会重复上架。
```
