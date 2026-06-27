# 2026-06-24 卖家精灵批次列表接口需求

## 1. 背景

AI筛选与定方案模块需要在前端提供“批次下拉框”，让用户选择卖家精灵选品模块已经采集完成的批次，再读取该批次下的真实候选品。

模块边界要求：

- 卖家精灵选品模块独立部署。
- AI筛选与定方案模块不直接读取卖家精灵选品模块数据库。
- 两个模块只通过HTTP API通信。
- AI模块前端只访问AI模块后端，AI模块后端再代理调用卖家精灵模块，避免跨端口CORS和模块耦合。

## 2. 统一格式

本需求使用“Markdown说明 + OpenAPI 3.1契约片段”的格式：

- Markdown：方便人阅读业务背景、字段来源、验收标准。
- OpenAPI 3.1：作为前后端和模块间的接口契约，可复制到OpenAPI文档或用于生成客户端。

接口仍遵循文档包中的统一响应格式：

```json
{
  "success": true,
  "data": {},
  "error": null,
  "request_id": "REQ_20260624_0001"
}
```

## 3. 接口归属

| 项目 | 说明 |
|---|---|
| 提供方 | 卖家精灵选品模块 |
| 调用方 | AI筛选与定方案模块 |
| 接口类型 | 查询接口 |
| API版本 | `/api/v1` |
| 是否幂等 | 是 |

## 4. 业务需求

卖家精灵选品模块需要提供稳定的批次列表接口，支持AI模块获取最新批次，用于下拉框选择。

AI模块预期调用：

```http
GET /api/v1/batches?page=1&page_size=20&sort_by=id&sort_order=desc&has_candidates=true
```

前端下拉框建议显示：

```text
BAT_20260623_US_019｜US｜测试店铺｜关新星｜95个候选品
```

默认选择第一条，也就是最新且有候选品的批次。

## 5. 接口定义

### 5.1 获取批次列表

```http
GET /api/v1/batches
```

### 5.2 Query参数

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|---|---:|---:|---:|---|
| `page` | integer | 否 | `1` | 页码，从1开始 |
| `page_size` | integer | 否 | `20` | 每页数量，建议限制1到100 |
| `sort_by` | string | 否 | `id` | 排序字段，至少支持`id`、`created_at`、`updated_at` |
| `sort_order` | string | 否 | `desc` | `asc`或`desc` |
| `site_code` | string | 否 | - | 用户自身站点，例如`US`、`AU` |
| `owner_name` | string | 否 | - | 负责人姓名 |
| `owner_initials` | string | 否 | - | 姓名缩写 |
| `batch_status` | string | 否 | - | 批次状态，例如`collected`、`collecting`、`failed` |
| `has_candidates` | boolean | 否 | - | `true`时只返回有候选品的批次 |

### 5.3 成功响应

```json
{
  "success": true,
  "data": {
    "items": [
      {
        "batch_id": "BAT_20260623_US_019",
        "site_code": "US",
        "store_name": "测试店铺",
        "brand_name": "TestBrand",
        "owner_name": "关新星",
        "owner_initials": "GXX",
        "batch_status": "collected",
        "candidate_count": 95,
        "collected_count": 95,
        "created_at": "2026-06-23T07:55:11+00:00",
        "updated_at": "2026-06-23T07:55:31+00:00"
      }
    ],
    "page": 1,
    "page_size": 20,
    "total": 19
  },
  "error": null,
  "request_id": "REQ_20260624_0001"
}
```

### 5.4 字段说明

| 字段 | 必填 | 说明 |
|---|---:|---|
| `batch_id` | 是 | 批次业务ID，AI模块后续会用它查询候选品 |
| `site_code` | 是 | 用户自身站点，不是卖家精灵筛选站点 |
| `store_name` | 是 | 店铺名称 |
| `brand_name` | 是 | 品牌名称 |
| `owner_name` | 是 | 负责人姓名，用于AI模块生成品名 |
| `owner_initials` | 是 | 姓名缩写，用于AI模块生成SKU |
| `batch_status` | 是 | 批次状态 |
| `candidate_count` | 是 | 当前批次候选品总数 |
| `collected_count` | 否 | 当前批次已采集完成候选品数量 |
| `created_at` | 是 | 批次创建时间，ISO 8601 |
| `updated_at` | 是 | 批次更新时间，ISO 8601 |

## 6. OpenAPI 3.1契约片段

```yaml
openapi: 3.1.0
info:
  title: SellerSprite Module Batch API
  version: 0.1.0
servers:
  - url: /api/v1
paths:
  /batches:
    get:
      summary: 查询卖家精灵选品批次列表
      description: |
        返回卖家精灵选品模块中的批次列表，供AI筛选与定方案模块做批次下拉框。
        调用方应优先使用 sort_by=id&sort_order=desc&has_candidates=true 获取最新可用批次。
      operationId: listSellerSpriteBatches
      parameters:
        - name: page
          in: query
          required: false
          schema:
            type: integer
            minimum: 1
            default: 1
        - name: page_size
          in: query
          required: false
          schema:
            type: integer
            minimum: 1
            maximum: 100
            default: 20
        - name: sort_by
          in: query
          required: false
          schema:
            type: string
            enum: [id, created_at, updated_at]
            default: id
        - name: sort_order
          in: query
          required: false
          schema:
            type: string
            enum: [asc, desc]
            default: desc
        - name: site_code
          in: query
          required: false
          schema:
            type: string
            minLength: 2
            maxLength: 8
        - name: owner_name
          in: query
          required: false
          schema:
            type: string
        - name: owner_initials
          in: query
          required: false
          schema:
            type: string
            minLength: 1
            maxLength: 8
        - name: batch_status
          in: query
          required: false
          schema:
            type: string
            enum: [screening, collecting, collected, failed, cancelled]
        - name: has_candidates
          in: query
          required: false
          schema:
            type: boolean
      responses:
        "200":
          description: OK
          content:
            application/json:
              schema:
                $ref: "#/components/schemas/ListSellerSpriteBatchesResponse"
components:
  schemas:
    ListSellerSpriteBatchesResponse:
      type: object
      required: [success, data, error, request_id]
      properties:
        success:
          type: boolean
          const: true
        data:
          $ref: "#/components/schemas/SellerSpriteBatchPage"
        error:
          type: "null"
        request_id:
          type: string
    SellerSpriteBatchPage:
      type: object
      required: [items, page, page_size, total]
      properties:
        items:
          type: array
          items:
            $ref: "#/components/schemas/SellerSpriteBatchSummary"
        page:
          type: integer
          minimum: 1
        page_size:
          type: integer
          minimum: 1
        total:
          type: integer
          minimum: 0
    SellerSpriteBatchSummary:
      type: object
      required:
        - batch_id
        - site_code
        - store_name
        - brand_name
        - owner_name
        - owner_initials
        - batch_status
        - candidate_count
        - created_at
        - updated_at
      properties:
        batch_id:
          type: string
          examples: [BAT_20260623_US_019]
        site_code:
          type: string
          examples: [US]
        store_name:
          type: string
          examples: [测试店铺]
        brand_name:
          type: string
          examples: [TestBrand]
        owner_name:
          type: string
          examples: [关新星]
        owner_initials:
          type: string
          examples: [GXX]
        batch_status:
          type: string
          examples: [collected]
        candidate_count:
          type: integer
          minimum: 0
          examples: [95]
        collected_count:
          type: integer
          minimum: 0
          examples: [95]
        created_at:
          type: string
          format: date-time
        updated_at:
          type: string
          format: date-time
```

## 7. 验收标准

1. 能通过`GET /api/v1/batches?page=1&page_size=20&sort_by=id&sort_order=desc&has_candidates=true`获取最新有候选品的批次。
2. 返回结构使用统一响应格式：`success`、`data`、`error`、`request_id`。
3. 每条批次至少包含：`batch_id`、`site_code`、`store_name`、`brand_name`、`owner_name`、`owner_initials`、`batch_status`、`candidate_count`、`created_at`、`updated_at`。
4. `has_candidates=true`时，不返回候选品数量为0的批次。
5. AI模块可以仅凭返回的`batch_id`继续调用候选品接口获取真实候选品。
