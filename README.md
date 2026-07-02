# 自动化电商模块工作区

这里是多个可独立部署模块的工作区。每个模块都有自己的代码、配置、数据、测试和启动方式。

## 模块

| 模块 | 目录 | 默认端口 | 职责 |
|---|---|---:|---|
| 卖家精灵选品模块 | `seller_sprite_module/` | 8001 | 调用卖家精灵，生成 Batch/Candidate |
| AI筛选与定方案模块 | `ai_plan_module/` | 8011 | 读取 Candidate，调用 AI，生成 ProductPlan |
| 合规/IP预筛模块 | `compliance_ip_module/` | 8021 | 对 Candidate/ProductPlan 字段执行合规与 IP 风险预筛，生成 RiskCheck |
| FBA利润计算模块 | `fba_profit_module/` | 8031 | 按 AU 站点费率估算 FBA/FBM 利润，提供利润计算 API |

## 启动顺序

先启动卖家精灵模块：

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\seller_sprite_module
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

再启动 AI 定方案模块：

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\ai_plan_module
python -m uvicorn ai_plan_app.main:app --host 127.0.0.1 --port 8011
```

再启动合规/IP预筛模块：

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\compliance_ip_module
python -m uvicorn compliance_app.main:app --host 127.0.0.1 --port 8021
```

再启动 FBA 利润计算模块：

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\fba_profit_module\backend
python -m uvicorn fba_profit_app.main:app --host 127.0.0.1 --port 8031
```

## 模块通信

AI 模块通过 HTTP 调用卖家精灵模块：

```env
SELLER_SPRITE_MODULE_BASE_URL=http://127.0.0.1:8001
```

合规/IP预筛模块由调用方通过 HTTP 传入 Candidate/ProductPlan 字段：

```http
GET  http://127.0.0.1:8021/
GET  http://127.0.0.1:8021/api/v1/batches/{batch_id}/risk-candidates
POST http://127.0.0.1:8021/api/v1/batches/{batch_id}/risk-check
POST http://127.0.0.1:8021/api/v1/product-plans/{plan_id}/risk-check
```

其他模块可通过 HTTP 调用 FBA 利润计算模块：

```http
GET  http://127.0.0.1:8031/api/v1/health
POST http://127.0.0.1:8031/api/v1/profit/calculate
POST http://127.0.0.1:8031/api/v1/fba-fee/estimate
```

批量合规筛选需要合规模块能访问 AI 定方案模块：

```env
AI_PLAN_MODULE_BASE_URL=http://127.0.0.1:8011
```

各模块不共享数据库，不直接互相 import 代码。

## 测试

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\seller_sprite_module
python -m pytest -q

cd C:\Users\WINDOWS\Documents\VScode\自动化电商\ai_plan_module
python -m pytest -q

cd C:\Users\WINDOWS\Documents\VScode\自动化电商\compliance_ip_module
python -m pytest -q

cd C:\Users\WINDOWS\Documents\VScode\自动化电商\fba_profit_module\backend
python -m pytest -q

cd C:\Users\WINDOWS\Documents\VScode\自动化电商\fba_profit_module\frontend
npm run build
```
