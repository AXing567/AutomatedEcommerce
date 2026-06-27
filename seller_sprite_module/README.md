# 卖家精灵选品模块

独立部署单元。负责创建选品批次、调用卖家精灵网页版接口采集真实候选品、按筛选条件落库 Candidate，并提供 HTTP API 给后续模块读取。

## 边界

本模块负责：

- Batch 批次
- Candidate 候选品
- SellerSprite 采集任务 IntegrationTask
- 采集异常 ExceptionCase
- 操作审计 AuditLog

本模块不负责：

- AI 定方案
- 合规/IP 预筛
- 1688 找货源
- 利润计算
- 上架/采购

## 运行

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\seller_sprite_module
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

访问：

- 前端：`http://127.0.0.1:8001/`
- API 文档：`http://127.0.0.1:8001/docs`
- 健康检查：`http://127.0.0.1:8001/api/v1/health`

## 配置

复制 `.env.example` 为 `.env` 后填写：

```env
DATABASE_URL=sqlite:///./data/seller_sprite_module.sqlite3
SELLERSPRITE_LOGIN_EMAIL=
SELLERSPRITE_LOGIN_PASSWORD=
```

也可以在本模块目录放 `账密.md`，格式：

```text
账：your@email.com
密：your-password
```

## 数据

默认数据库：

```text
seller_sprite_module/data/seller_sprite_module.sqlite3
```

卖家精灵 cookie 缓存：

```text
seller_sprite_module/data/sellersprite_cookie_cache.txt
```

## 测试

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\seller_sprite_module
python -m pytest -q
```

## 对外接口

常用接口：

```text
GET  /api/v1/health
POST /api/v1/batches
GET  /api/v1/batches
GET  /api/v1/batches/{batch_id}
POST /api/v1/batches/{batch_id}/seller-sprite-collection-tasks
GET  /api/v1/seller-sprite/collection-tasks
GET  /api/v1/seller-sprite/collection-tasks/{task_id}
GET  /api/v1/candidates
GET  /api/v1/candidates/{candidate_id}
POST /api/v1/candidates/import
GET  /api/v1/exceptions
GET  /api/v1/audit-logs
```

后续模块只能通过 HTTP API 读取本模块数据，不直接读本模块数据库。
