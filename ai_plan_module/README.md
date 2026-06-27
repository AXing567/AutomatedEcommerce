# AI筛选与定方案模块

独立模块项目。它不直接读取卖家精灵模块数据库，只通过 HTTP API 读取第一个模块的 Batch/Candidate 数据，并在本模块自己的 SQLite 数据库中保存 ProductPlan、AIRecord、ExceptionCase 和 AuditLog。

## 启动

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\ai_plan_module
$env:SELLER_SPRITE_MODULE_BASE_URL="http://127.0.0.1:8001"
python -m uvicorn ai_plan_app.main:app --host 127.0.0.1 --port 8011
```

访问：

- 前端：`http://127.0.0.1:8011/`
- API 文档：`http://127.0.0.1:8011/docs`

## 当前边界

- 使用第一个模块的真实 Candidate 数据。
- 第一版内置规则型 AIPlanAdapter，用于跑通 JSON 输出、SKU 校验、标签校验和 ProductPlan 落库。
- 后续可替换为真实大模型适配器。
