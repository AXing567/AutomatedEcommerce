# YMX上架模块 v0.4

## 1. 模块目标

对接YMX能力，为人工通过的商品方案生成上架标题、五点、详情描述、搜索词和上架图片，并在人工审核图片一致性后执行一键上架，上架成功后回写我们的ASIN。

---

## 2. 模块边界

### 2.1 本模块负责

```text
1. 创建ListingTask。
2. 上架前分配UPC。
3. 将合格商品字段推送给YMXAdapter。
4. 接收或拉取YMX生成的文案和图片。
5. 展示AI生成图片、采购图、竞品图供人工审核。
6. 图片审核通过后执行上架。
7. 上架成功后回写listing_asin和listing_status。
```

### 2.2 本模块不负责

```text
1. 不决定商品是否进入上架，必须来自manual_approved。
2. 不找货源。
3. 不计算利润。
4. 不采购。
5. 不处理后续履约。
```

---

## 3. 触发方式

```text
1. 商品决策台点击“推送YMX”。
2. API触发：POST /product-plans/{plan_id}/create-listing-task。
3. YMX回调或系统定时查询上架状态。
```

---

## 4. 前置条件

```text
1. ProductPlan.plan_status = manual_approved。
2. SourcePlan.source_review_status = approved。
3. ProfitCheck.profit_result = pass，或有人工强制放行记录。
4. 风险审核已通过或不需要审核。
5. UPC池存在可用UPC。
```

---

## 5. 输入字段

| 字段名 | 中文含义 | 类型 | 必填 | 来源对象 | 说明 |
|---|---|---|---|---|---|
| plan_id | 商品方案ID | string | 是 | ProductPlan | 上架对象 |
| source_id | 货源方案ID | string | 是 | SourcePlan | 提供采购图和货源信息 |
| sku_final | 正式SKU | string | 是 | ListingTask/ProductPlan | 上架使用 |
| product_name_final | 正式品名 | string | 是 | ListingTask/ProductPlan | 上架使用 |
| upc_code | UPC | string | 是 | UPCPool | 上架前分配 |
| our_listing_price | 定价 | decimal | 是 | ProductPlan | 上架价格 |
| source_product_image_url | 采购图 | string | 是 | SourcePlan | 图片审核参考 |
| competitor_main_image_url | 竞品图 | string | 是 | Candidate | 图片审核参考 |
| brand_name | 品牌名 | string | 是 | Batch | 上架使用 |
| store_name | 店铺名 | string | 是 | Batch | 上架使用 |

---

## 6. 输出字段

| 字段名 | 中文含义 | 类型 | 写入对象 | 说明 |
|---|---|---|---|---|
| listing_task_id | 上架任务ID | string | ListingTask | 系统生成 |
| ymx_task_id | YMX任务ID | string | ListingTask | 外部任务ID |
| listing_title | 上架标题 | string | ListingTask | YMX生成 |
| listing_bullet_points | 五点 | json/text | ListingTask | YMX生成 |
| listing_description | 详情描述 | text | ListingTask | YMX生成 |
| listing_search_terms | 搜索词 | text | ListingTask | YMX生成 |
| listing_image_urls | 上架图片链接 | json | ListingTask | YMX生成 |
| image_review_status | 图片审核状态 | enum | ListingTask | pending/approved/rejected |
| listing_status | 上架状态 | enum | ListingTask | pending/success/failed |
| listing_asin | 上架后的ASIN | string | ListingTask | 成功后回写 |

---

## 7. 核心处理流程

```text
1. 用户在商品决策台选择人工通过的商品方案。
2. 系统创建ListingTask。
3. UPC池模块分配UPC，状态reserved。
4. 系统将商品字段推送给YMXAdapter。
5. YMX生成文案和图片。
6. 系统回写文案和图片到ListingTask。
7. 人工审核：AI生成图片与采购图片是否一致。
8. 图片审核通过后，系统允许一键上架。
9. 上架成功后，YMXAdapter回写listing_asin。
10. UPC状态从reserved变为locked。
11. ProductPlan状态变为listing_success。
12. 上架成功商品进入采购池。
```

---

## 8. 状态变化

| 场景 | 原状态 | 新状态 |
|---|---|---|
| 创建上架任务 | ProductPlan.manual_approved | ProductPlan.listing_material_generating |
| YMX生成资料 | ListingTask.created | ListingTask.material_generated |
| 待图片审核 | ListingTask.material_generated | ListingTask.image_review_pending |
| 图片通过 | ListingTask.image_review_pending | ListingTask.image_approved |
| 图片不一致 | ListingTask.image_review_pending | ListingTask.image_rejected |
| 上架成功 | ListingTask.listing_pending | ListingTask.listing_success |
| 上架失败 | ListingTask.listing_pending | ListingTask.listing_failed |

---

## 9. 异常处理

| 异常 | 判断条件 | 异常池 | 系统动作 |
|---|---|---|---|
| 无可用UPC | UPCPool无available | UPC异常池 | 阻止创建ListingTask |
| YMX生成失败 | YMXAdapter返回失败 | YMX任务异常池 | 允许重试 |
| 图片不一致 | 人工驳回 | 图片不一致池 | 允许重新生成 |
| 上架失败 | YMX/亚马逊失败 | 上架失败池 | 保存失败原因 |
| 未人工审核图片 | image_review_status!=approved | 图片审核池 | 阻止上架 |

---

## 10. 人工干预点

```text
1. 人工审核标题、五点、描述、搜索词。
2. 人工审核AI生成图片与采购图片是否一致。
3. 人工审核AI图片是否过度接近竞品图。
4. 人工可以要求重新生成图片。
5. 人工可以确认上架失败是否重试或关闭。
```

---

## 11. 验收标准

```text
Given 一个ProductPlan已人工通过且货源/利润/风险都已满足
When 用户点击推送YMX
Then 系统创建ListingTask
And 分配UPC
And 调用YMXAdapter
```

```text
Given ListingTask图片审核未通过
When 用户尝试一键上架
Then 系统应拒绝上架
And 提示图片未审核通过
```

```text
Given YMX回写listing_asin
When 系统处理回写
Then listing_status = success
And UPC状态 = locked
And ProductPlan状态 = listing_success
```

---

## 12. Codex开发任务

```text
请实现YMX上架模块：
1. 创建 ListingTask 表。
2. 实现 YMXAdapter，先支持mock。
3. 实现创建ListingTask接口。
4. 调用UPC池预占UPC。
5. 实现文案图片回写接口。
6. 实现图片审核动作。
7. 实现上架状态回写。
8. 上架成功后锁定UPC，并允许进入采购池。
9. 编写测试：创建任务、无UPC、图片未审核阻断、上架成功回写。
```

---

## 13. 接口与事件设计（v0.5新增）

完整接口契约见：`../06_接口与事件契约/06_YMXAdapter接口契约.md` 与 `../06_接口与事件契约/01_API接口总览.md`。

### 13.1 中枢系统对外API

| 接口 | 方法 | 用途 | 调用方 | 状态影响 |
|---|---|---|---|---|
| `/api/v1/product-plans/{plan_id}/send-to-ymx` | POST | 创建ListingTask并推送YMX | 商品决策台 | ProductPlan进入listing_material_generating |
| `/api/v1/listing-tasks/{listing_task_id}` | GET | 查询上架任务详情 | 商品决策台/YMX模块 | 无 |
| `/api/v1/listing-tasks/{listing_task_id}/image-review` | POST | 人工审核图片一致性 | 商品决策台 | image_review_status更新 |
| `/api/v1/listing-tasks/{listing_task_id}/submit-listing` | POST | 图片通过后执行上架 | 商品决策台/YMX模块 | ListingTask进入listing_pending |

### 13.2 YMX回调中枢API

| 接口 | 方法 | 用途 | 调用方 | 状态影响 |
|---|---|---|---|---|
| `/api/v1/callbacks/ymx/listing-materials` | POST | 回写标题、五点、描述、搜索词、图片 | YMXAdapter | ListingTask进入image_review_pending |
| `/api/v1/callbacks/ymx/listing-status` | POST | 回写上架成功/失败状态和ASIN | YMXAdapter | listing_success/listing_failed |
| `/api/v1/callbacks/ymx/errors` | POST | 回写任务异常 | YMXAdapter | 创建ExceptionCase |

### 13.3 输入事件

| 事件名 | 触发时机 | 本模块动作 |
|---|---|---|
| `product_plan.manual_approved` | 商品方案人工通过 | 等待推送YMX |
| `listing_task.requested` | 用户点击推送YMX | 调用YMXAdapter |
| `image_review.approved` | 图片审核通过 | 允许执行上架 |

### 13.4 输出事件

| 事件名 | 触发时机 | 消费者 |
|---|---|---|
| `listing_task.created` | 创建上架任务 | YMXAdapter/UPC池 |
| `listing_material.generated` | YMX回写文案图片 | 商品决策台 |
| `listing_task.listed_success` | 上架成功 | 采购模块、UPC池 |
| `listing_task.listed_failed` | 上架失败 | 上架失败池 |

### 13.5 接入方式

YMX可以采用两种方式接入：

```text
1. 中枢主动调用YMX本地服务：适合宇哥将YMX包装成本地HTTP服务。
2. YMX主动从中枢拉任务：适合YMX以浏览器插件为主，不方便被局域网直接调用。
```

不管采用哪种方式，最终必须把任务状态、文案图片、上架ASIN、失败原因回写到中枢。
