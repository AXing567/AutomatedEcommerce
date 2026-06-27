# MVP选品到利润闭环验收用例 v0.4

> MVP目标：跑通“卖家精灵候选品 → AI定方案 → 合规/IP预筛 → 找货源/人工确认 → 利润计算 → 商品决策台人工通过/排除”。

---

## 1. 批次创建验收

```text
Given 用户输入站点、店铺、品牌、负责人、姓名拼音缩写、选品指标
When 用户创建批次
Then 系统应生成batch_id
And batch_status = created
And default_ad_rate = 0.15
And profit_threshold = 0.10
And default_purchase_quantity = 10
```

---

## 2. 卖家精灵采集验收

```text
Given 已存在有效Batch
When 用户点击“开始采集”
Then 系统应创建IntegrationTask
And 调用SellerSpriteAdapter
And 生成Candidate记录
And Candidate至少包含competitor_asin、competitor_title、competitor_main_image_url
```

异常：

```text
Given 候选品缺少主图
When 系统保存Candidate
Then candidate_status = data_incomplete
And 创建数据不完整异常
And 不自动进入AI定方案
```

---

## 3. AI定方案验收

```text
Given 一个Candidate状态为collected
When 用户触发AI定方案
Then 系统应生成1条或多条ProductPlan
And 每条ProductPlan包含our_pcs_count、our_listing_price、sku_draft、product_name_draft、estimated_purchase_price_tag、estimated_weight_tag、estimated_volume_tag
```

异常：

```text
Given AI返回非法JSON
When 系统解析AI输出
Then 不创建ProductPlan
And 创建AI输出异常
And 保存AI原始输出
```

---

## 4. 合规/IP预筛验收

```text
Given 一个ProductPlan已生成
When 系统执行合规/IP预筛
Then 写入compliance_result、ip_risk_level、risk_tags、risk_reason
```

```text
Given ip_risk_level = high
When 系统保存风险结果
Then risk_review_required = true
And risk_review_status = pending
And 不允许自动进入上架准备
```

---

## 5. 找货源验收

```text
Given 一个ProductPlan风险通过
When 用户触发找货源
Then 系统应创建SourcePlan草稿
And SourcePlan至少包含source_1688_url、source_sku_name、source_product_image_url
```

```text
Given 用户手动确认货源
When 用户填写发货后长宽高、重量、单个运费、10个运费并点击确认
Then source_review_status = approved
And ProductPlan状态变为source_confirmed
```

异常：

```text
Given SourcePlan缺少verified_package_weight_g
When 用户点击确认货源
Then 系统应阻止确认
And 提示缺少发货后重量
```

---

## 6. 利润计算验收

```text
Given ProductPlan有定价且SourcePlan已确认
When 系统执行利润计算
Then 系统生成ProfitCheck
And 输出estimated_profit_rate、profit_tag、profit_result
```

```text
Given estimated_profit_rate = 0.18
When 利润计算完成
Then profit_tag = 良
And profit_result = pass
And ProductPlan状态变为profit_passed
```

```text
Given estimated_profit_rate = 0.08
When 利润计算完成
Then profit_tag = 差
And profit_result = reject
And ProductPlan状态变为profit_failed
And 创建利润不足异常
```

---

## 7. 商品决策台验收

```text
Given 一个批次下存在多个ProductPlan
When 用户进入商品决策台
Then 系统应展示竞品图、标题、ASIN、我们的定价、SKU草稿、货源链接、利润标签、当前状态
```

```text
Given ProductPlan状态为profit_passed
When 用户点击人工通过
Then ProductPlan状态变为manual_approved
And 创建ReviewRecord
And 创建AuditLog
```

```text
Given ProductPlan利润率<10%
When 用户点击人工通过
Then 系统要求填写强制放行原因
And 不覆盖profit_tag=差
```
