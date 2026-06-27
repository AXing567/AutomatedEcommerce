# 合规/IP预筛模块

独立模块项目。它不直接读取其他模块数据库，也不 import 其他模块代码；调用方把 Candidate/ProductPlan 所需字段通过 HTTP 请求传入，本模块在自己的 SQLite 数据库中保存 RiskCheck、PlanRiskState、ReviewRecord、ExceptionCase 和 AuditLog。

## 启动

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\compliance_ip_module
python -m uvicorn compliance_app.main:app --host 127.0.0.1 --port 8021
```

访问：

- 前端调试台：`http://127.0.0.1:8021/`
- API 文档：`http://127.0.0.1:8021/docs`
- 健康检查：`http://127.0.0.1:8021/api/v1/health`

## 当前边界

- 默认使用 OpenAI 兼容合规适配器执行 AI 预筛，可配置 `COMPLIANCE_ENABLE_WEB_SEARCH=true`、`COMPLIANCE_WEB_SEARCH_MODE=presearch` 和 `COMPLIANCE_REASONING_EFFORT=xhigh` 开启联网搜索 + XHIGH 推理；规则型 `RuleMockComplianceSkillAdapter` 保留为测试和兜底模式。
- 人工风险审核只更新 `risk_review_status` 和审核记录，不覆盖原始 `compliance_result`、`ip_risk_level`、`risk_tags`、`risk_reason`。
- 高风险、reject、unknown 或待审核商品默认不能通过上架准入检查，人工审核 `approved` 后可以放行。
- 调试台可从下拉框选择批次，从 AI 定方案模块读取 `manual_approved` ProductPlan，并通过后端批量接口按并发数触发合规/IP预筛。
- 调试台底部风险状态、检查历史和异常池会随当前批次切换，只显示当前批次方案相关记录。
- 调试台提供 AI 系统提示词设置区，保存后写入本模块 SQLite，并用于后续 AI 预筛。

## 批量筛选前置配置

合规模块通过 HTTP 调用 AI 定方案模块，不共享数据库。默认地址：

```env
AI_PLAN_MODULE_BASE_URL=http://127.0.0.1:8011
```

使用批量筛选前，请先启动 AI 定方案模块，并确保该批次已有 `plan_status=manual_approved` 的 ProductPlan。

## AI 合规适配器配置

```env
COMPLIANCE_ADAPTER_MODE=openai
COMPLIANCE_OPENAI_BASE_URL=http://154.12.57.143:8979/v1
COMPLIANCE_OPENAI_MODEL=gpt-5.5
COMPLIANCE_OPENAI_API_SURFACE=chat_completions
COMPLIANCE_REASONING_EFFORT=xhigh
COMPLIANCE_ENABLE_WEB_SEARCH=true
COMPLIANCE_WEB_SEARCH_MODE=presearch
COMPLIANCE_WEB_SEARCH_PROVIDER=jina_bing
COMPLIANCE_WEB_SEARCH_TOOL_TYPE=web_search
COMPLIANCE_WEB_SEARCH_TOOL_CHOICE=required
COMPLIANCE_WEB_SEARCH_CONTEXT_SIZE=medium
COMPLIANCE_WEB_SEARCH_MAX_RESULTS=5
COMPLIANCE_WEB_SEARCH_TIMEOUT_SECONDS=12
COMPLIANCE_AI_TIMEOUT_SECONDS=180
```

说明：

- 当前兼容服务支持 `/chat/completions + reasoning_effort=xhigh`，但 `/responses` 返回上游 502；因此默认使用 `presearch`：本模块先通过 `jina_bing` 联网搜索，再把搜索上下文交给 AI 做 XHIGH 分析。
- 如果后续 AI 网关支持 Responses API 原生工具搜索，可切换为 `COMPLIANCE_OPENAI_API_SURFACE=responses` 和 `COMPLIANCE_WEB_SEARCH_MODE=responses_tool`。

## 核心接口

```http
GET  /
GET  /api/v1/upstream/batches
GET  /api/v1/batches/{batch_id}/risk-candidates
POST /api/v1/batches/{batch_id}/risk-check
GET  /api/v1/prompt-configs/compliance-risk-check
PUT  /api/v1/prompt-configs/compliance-risk-check
POST /api/v1/product-plans/{plan_id}/risk-check
POST /api/v1/product-plans/{plan_id}/risk-review
POST /api/v1/product-plans/{plan_id}/listing-gate
GET  /api/v1/product-plans/{plan_id}/risk-state
GET  /api/v1/risk-states
GET  /api/v1/risk-checks/{risk_check_id}
```

## 测试

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\compliance_ip_module
python -m pytest -q
```
