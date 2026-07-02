# FBA 利润计算模块

独立部署单元。负责按 Amazon AU 站点费率估算 FBA/FBM 利润，并提供 HTTP API 给后续模块调用。本模块不直接读取其他模块数据库，也不 import 其他模块代码。

## 当前范围

- 第一版站点：Amazon Australia (`AU`)
- 规则版本：`sellersprite_au_fba_2026_06_30`
- 支持 FBA/FBM 两种履约方式
- 支持 AU 类目 referral fee、FBA 低价费率、尺寸/重量分段、体积重、淡旺季仓储费、库龄附加费、GST、推广成本、退货售后和 break-even price
- 默认成本币种为 CNY，销售币种为 AUD，通过 `exchange_rate_to_cost_currency` 换算

费率来源：

- Amazon AU seller fees: https://sell.amazon.com.au/pricing
- SellerSprite calculator workflow reference: https://www.sellersprite.com/en/help/Amazon-FBA-profit-calculator-User-Guide
- SellerSprite calculator JS / API:
  - 头程：`max(实重kg, 体积重kg) * 销量` 匹配运输方式价目区间，再按 `单价 * 总计费重 / 销量` 得到单件头程。
  - 尾程：SellerSprite 前端调用 `/v3/api/tools/fba-calculator/fba/calculate/AU?type=fbaFreight`，本模块已按 AU 样本反推成本地分段表，例如 `32x17x14cm, 1360g -> A$9.71`。

## 运行

后端：

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\fba_profit_module\backend
python -m pip install -r requirements.txt
python -m uvicorn fba_profit_app.main:app --host 127.0.0.1 --port 8031
```

前端调试台：

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\fba_profit_module\frontend
npm install
npm run dev
```

访问：

- 前端：`http://127.0.0.1:5174/`
- 后端文档：`http://127.0.0.1:8031/docs`
- 健康检查：`http://127.0.0.1:8031/api/v1/health`

也可以构建前端：

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\fba_profit_module\frontend
npm run build
```

构建后访问后端根路径 `http://127.0.0.1:8031/`。

## 核心接口

```http
GET  /api/v1/health
GET  /api/v1/marketplaces
GET  /api/v1/fee-rules
POST /api/v1/fba-fee/estimate
POST /api/v1/shipping/inbound-estimate
POST /api/v1/profit/calculate
POST /api/v1/profit/scenarios
POST /api/v1/calculations
GET  /api/v1/calculations
GET  /api/v1/calculations/{calculation_id}
```

最常用接口：

```http
POST /api/v1/profit/calculate
Content-Type: application/json
```

```json
{
  "marketplace": "AU",
  "fulfillment_method": "FBA",
  "sale_count": 100,
  "listing_currency": "AUD",
  "cost_currency": "CNY",
  "exchange_rate_to_cost_currency": 4.8,
  "selling_price": 39.99,
  "shipping_income": 0,
  "dimensions": {
    "length_cm": 32,
    "width_cm": 17,
    "height_cm": 14,
    "weight_g": 1360
  },
  "costs": {
    "product_purchase_cost": 42,
    "first_freight": 8,
    "other_purchase_cost": 2,
    "tariff": 0.03,
    "tariff_unit": "percent",
    "tax_rate": 0.1,
    "prices_include_tax": true,
    "tax_on_shipping": true
  },
  "marketing": {
    "advertising_ratio": 0.08,
    "promotion_ratio": 0.03,
    "external_marketing_ratio": 0.02
  },
  "returns": {
    "return_total_quantity": 3,
    "return_resalable_quantity": 1,
    "return_rate_threshold": 0.02,
    "return_processing_fee": 0.8
  },
  "amazon_fees": {
    "product_category": "home_kitchen",
    "storage_months": 1
  }
}
```

返回结果会包含：

- `income`
- `product_cost`
- `marketing_cost`
- `amazon_fee`
- `after_sale_cost`
- `referral_fee`
- `fba_fee_estimate`
- `results`：淡季 `off_peak` 与旺季 `peak` 利润结果
- `warnings`：大件准入、尺寸重量缺失等提示

## 测试

```powershell
cd C:\Users\WINDOWS\Documents\VScode\自动化电商\fba_profit_module\backend
python -m pytest -q

cd C:\Users\WINDOWS\Documents\VScode\自动化电商\fba_profit_module\frontend
npm run build
npm audit
```
