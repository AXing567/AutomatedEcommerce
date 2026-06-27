# UPC池模块 v0.4

## 1. 模块目标

管理UPC的可用、预占、锁定、释放与作废，确保UPC只在上架前分配，上架成功后锁定，避免过早消耗和重复使用。

---

## 2. 模块边界

### 2.1 本模块负责

```text
1. 导入和管理UPC池。
2. 在YMX上架前为ListingTask预占UPC。
3. 上架成功后锁定UPC。
4. 上架失败或取消时按规则释放UPC。
5. 记录UPC绑定SKU、ListingTask、状态变化。
```

### 2.2 本模块不负责

```text
1. 不生成SKU。
2. 不生成上架文案。
3. 不执行上架。
4. 不判断商品是否能做。
```

---

## 3. 触发方式

```text
1. 用户在上架准备阶段点击“分配UPC”。
2. 系统创建ListingTask时自动预占UPC。
3. YMX上架成功回写后自动锁定UPC。
4. 人工取消上架时释放UPC。
```

---

## 4. 前置条件

```text
1. ProductPlan状态为manual_approved。
2. 准备创建ListingTask。
3. UPCPool中存在available状态的UPC。
```

---

## 5. 输入字段

| 字段名 | 中文含义 | 类型 | 必填 | 来源对象 | 说明 |
|---|---|---|---|---|---|
| listing_task_id | 上架任务ID | string | 是 | ListingTask | UPC绑定对象 |
| sku_final | 正式SKU | string | 是 | ListingTask/ProductPlan | 上架使用 |
| product_name_final | 正式品名 | string | 是 | ListingTask/ProductPlan | 上架使用 |
| batch_id | 批次ID | string | 是 | ProductPlan | 追踪来源 |

---

## 6. 输出字段

| 字段名 | 中文含义 | 类型 | 写入对象 | 说明 |
|---|---|---|---|---|
| upc_code | UPC码 | string | ListingTask/UPCPool | 分配结果 |
| upc_status | UPC状态 | enum | UPCPool | available/reserved/locked/released/invalid |
| reserved_at | 预占时间 | datetime | UPCPool | 创建ListingTask时 |
| locked_at | 锁定时间 | datetime | UPCPool | 上架成功时 |
| released_at | 释放时间 | datetime | UPCPool | 上架取消/失败释放时 |

---

## 7. 核心处理流程

```text
1. 系统确认ProductPlan已人工通过。
2. 创建ListingTask。
3. 系统从UPCPool选择一个available UPC。
4. UPC状态变为reserved，并绑定listing_task_id和sku_final。
5. YMX上架成功后，UPC状态变为locked。
6. 上架失败且人工确认不再使用时，UPC状态变为released。
7. UPC异常时进入UPC异常池。
```

---

## 8. 状态变化

| 场景 | 原状态 | 新状态 |
|---|---|---|
| 导入UPC | 无 | available |
| 上架前分配 | available | reserved |
| 上架成功 | reserved | locked |
| 上架取消释放 | reserved | released |
| UPC不可用 | available/reserved | invalid |

---

## 9. 异常处理

| 异常 | 判断条件 | 异常池 | 系统动作 |
|---|---|---|---|
| 无可用UPC | 无available UPC | UPC异常池 | 阻止创建ListingTask |
| UPC重复绑定 | UPC已reserved/locked | UPC异常池 | 阻止分配 |
| 上架成功但UPC未锁定 | 回写异常 | UPC异常池 | 待人工处理 |
| 释放失败 | 状态不允许释放 | UPC异常池 | 阻止操作 |

---

## 10. 人工干预点

```text
1. 人工可以导入UPC。
2. 人工可以将UPC标记为invalid。
3. 人工可以释放reserved状态UPC。
4. locked状态UPC默认不可释放，除非管理员特殊处理并写原因。
```

---

## 11. 验收标准

```text
Given 一个ProductPlan已人工通过
When 系统创建ListingTask
Then 系统应分配一个available UPC
And UPC状态变为reserved
```

```text
Given ListingTask上架成功
When YMX回写上架后的ASIN
Then UPC状态应变为locked
And 绑定sku_final和listing_task_id
```

---

## 12. Codex开发任务

```text
请实现UPC池模块：
1. 创建 UPCPool 表。
2. 实现UPC导入接口。
3. 实现预占UPC接口。
4. 实现锁定UPC接口。
5. 实现释放UPC接口。
6. 实现并发分配保护，避免重复分配。
7. 写ReviewRecord和AuditLog。
8. 编写测试：分配、锁定、释放、无可用UPC、重复分配。
```

---

## 13. 接口与事件设计（v0.5新增）

完整接口契约见：`../06_接口与事件契约/01_API接口总览.md`。

### 13.1 对外API

| 接口 | 方法 | 用途 | 调用方 | 状态影响 |
|---|---|---|---|---|
| `/api/v1/upc-pool/import` | POST | 导入UPC池 | 管理员 | 创建UPCPool记录 |
| `/api/v1/upc-pool/available-count` | GET | 查询可用UPC数量 | YMX上架模块/前端 | 无 |
| `/api/v1/listing-tasks/{listing_task_id}/reserve-upc` | POST | 上架前预占UPC | YMX上架模块 | UPC available→reserved |
| `/api/v1/listing-tasks/{listing_task_id}/lock-upc` | POST | 上架成功后锁定UPC | YMX上架模块 | UPC reserved→locked |
| `/api/v1/listing-tasks/{listing_task_id}/release-upc` | POST | 上架失败或取消后释放UPC | 管理员/上架模块 | UPC reserved→released/available |

### 13.2 输入事件

| 事件名 | 触发时机 | 本模块动作 |
|---|---|---|
| `listing_task.requested` | 创建上架任务前 | 预占UPC |
| `listing_task.listed_success` | 上架成功 | 锁定UPC |
| `listing_task.cancelled` | 上架取消 | 释放UPC |

### 13.3 输出事件

| 事件名 | 触发时机 | 消费者 |
|---|---|---|
| `upc.reserved` | UPC预占成功 | YMX上架模块 |
| `upc.locked` | UPC锁定成功 | 商品决策台 |
| `upc.exception` | UPC不足/重复/不可用 | 异常池 |

### 13.4 接口约束

UPC只在上架前预占，上架成功后锁定。AI筛选、找货源、利润计算阶段不得占用UPC。
