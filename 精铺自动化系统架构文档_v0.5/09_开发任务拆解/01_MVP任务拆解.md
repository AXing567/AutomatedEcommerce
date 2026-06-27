# MVP开发任务拆解 v0.4

> MVP目标：卖家精灵候选品 → AI定方案 → 货源确认 → 利润计算 → 商品决策台人工通过/排除。

---

## 1. 后端基础任务

```text
T001 创建项目基础结构。
T002 创建数据库迁移机制。
T003 创建枚举定义：状态、标签、异常类型、审核动作。
T004 创建基础ID生成器。
T005 创建统一错误返回格式。
T006 创建 ExceptionCase 服务。
T007 创建 ReviewRecord 和 AuditLog 服务。
```

---

## 2. 数据模型任务

```text
T101 创建 Batch 表。
T102 创建 Candidate 表。
T103 创建 ProductPlan 表。
T104 创建 SourcePlan 表。
T105 创建 ProfitCheck 表。
T106 创建 ExceptionCase 表。
T107 创建 ReviewRecord 表。
T108 创建 AuditLog 表。
T109 创建 IntegrationTask 表。
```

---

## 3. MVP模块任务

```text
T201 实现批次创建接口。
T202 实现候选品手动导入接口。
T203 实现 SellerSpriteAdapter mock。
T204 实现卖家精灵采集触发接口。
T205 实现 AIPlanAdapter mock。
T206 实现 AI定方案接口。
T207 实现 AI输出JSON校验。
T208 实现风险预筛 mock。
T209 实现 SourcePlan 手动创建/编辑接口。
T210 实现确认货源动作。
T211 实现 FBACalculatorAdapter mock。
T212 实现利润计算接口。
T213 实现商品决策台列表接口。
T214 实现人工通过/排除接口。
T215 实现字段修改留痕。
```

---

## 4. 前端基础任务

```text
T301 批次创建页面。
T302 候选品列表页面。
T303 商品方案列表/决策台页面。
T304 商品方案详情抽屉或详情页。
T305 货源字段编辑区。
T306 利润结果展示区。
T307 人工审核弹窗。
T308 异常展示区。
T309 操作日志展示区。
```

---

## 5. 验收任务

```text
T401 准备10条候选品mock数据。
T402 验证AI生成多方案。
T403 验证手动确认货源。
T404 验证利润计算标签：优/良/差。
T405 验证利润<10%默认排除。
T406 验证人工强制放行必须填写原因。
T407 验证字段修改写AuditLog。
T408 验证MVP完整链路。
```

---

## 6. MVP不做事项

```text
1. 不做真实YMX上架。
2. 不做真实领星采购。
3. 不做完整降价队列。
4. 不做履约链路。
5. 不做复杂权限。
6. 不做完整OpenAPI文档。
```
