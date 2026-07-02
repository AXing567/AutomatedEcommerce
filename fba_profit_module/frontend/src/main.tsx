import React from "react";
import ReactDOM from "react-dom/client";
import {
  Activity,
  Calculator,
  Copy,
  Database,
  PackageCheck,
  RefreshCcw,
  Save,
  Ship,
  TrendingUp
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";
import "./styles.css";

type FulfillmentMethod = "FBA" | "FBM";
type ShippingMode = "manual" | "auto";
type ShippingMethod = "O" | "A" | "S";
type NumberValue = number | "";

type SeasonResult = {
  season: "off_peak" | "peak";
  income_total: number;
  total_cost: number;
  net_profit: number;
  net_profit_cost_currency: number;
  profit_margin: number;
  roi: number;
  break_even_price: number;
};

type ShippingEstimate = {
  rule_version: string;
  marketplace: "AU";
  method: ShippingMethod;
  method_name: string;
  mode: ShippingMode;
  unit_price_cny_per_kg: number;
  actual_weight_kg: number;
  volume_weight_kg: number;
  chargeable_weight_kg_per_unit: number;
  chargeable_weight_kg_total: number;
  first_freight_cny_per_unit: number;
  first_freight_cny_total: number;
  conversion_ratio: number;
  warnings: string[];
};

type CalculationResult = {
  fee_rule_version: string;
  marketplace: "AU";
  fulfillment_method: FulfillmentMethod;
  listing_currency: "AUD";
  cost_currency: "AUD" | "CNY";
  exchange_rate_to_cost_currency: number;
  income: { total: number; items: Record<string, number> };
  product_cost: { total: number; items: Record<string, number> };
  marketing_cost: { total: number; items: Record<string, number> };
  amazon_fee: { total: number; items: Record<string, number> };
  after_sale_cost: { total: number; items: Record<string, number> };
  referral_fee: {
    category_code: string;
    category_name: string;
    rate_description: string;
    fee_per_unit: number;
    total_fee: number;
  };
  fba_fee_estimate: null | {
    size_tier: string;
    size_tier_label: string;
    billable_weight_g: number;
    dimensional_weight_g: number;
    fulfillment_fee_per_unit: number;
    storage_fee_per_unit_off_peak: number;
    storage_fee_per_unit_peak: number;
    low_price_applied: boolean;
    warnings: string[];
  };
  shipping_estimate: ShippingEstimate | null;
  results: SeasonResult[];
  warnings: string[];
};

type ScenarioItem = {
  selling_price: number;
  advertising_ratio: number;
  off_peak_profit: number;
  peak_profit: number | null;
  off_peak_margin: number;
  peak_margin: number | null;
};

type ProfitPayload = {
  marketplace: "AU";
  fulfillment_method: FulfillmentMethod;
  sku: string | null;
  product_name: string | null;
  sale_count: number;
  listing_currency: "AUD";
  cost_currency: "CNY";
  exchange_rate_to_cost_currency: number;
  selling_price: number;
  shipping_income: number;
  dimensions: { length_cm: number; width_cm: number; height_cm: number; weight_g: number };
  costs: {
    product_purchase_cost: number;
    first_freight: number;
    other_purchase_cost: number;
    tariff: number;
    tariff_unit: "percent";
    tax_rate: number;
    prices_include_tax: boolean;
    tax_on_shipping: boolean;
  };
  inbound_shipping: {
    mode: ShippingMode;
    method: ShippingMethod;
    conversion_ratio: number;
    manual_first_freight: number | null;
  };
  marketing: { advertising_ratio: number; promotion_ratio: number; external_marketing_ratio: number };
  returns: {
    return_total_quantity: number;
    return_resalable_quantity: number;
    return_rate_threshold: number;
    return_processing_fee: number;
  };
  amazon_fees: {
    product_category: string;
    referral_fee_override: number | null;
    fba_fulfillment_fee_override: number | null;
    fbm_seller_delivery_fee: number;
    fbm_storage_fee: number;
    storage_months: number;
    inventory_age_days: number | null;
  };
  flags: {
    is_apparel: boolean;
    contains_battery: boolean;
    is_tv: boolean;
    is_meltable_or_frozen: boolean;
    is_low_price_program: boolean;
  };
};

const categories = [
  ["home_kitchen", "Home and Kitchen"],
  ["beauty_health_personal_care", "Beauty / Health"],
  ["clothing_accessories", "Clothing"],
  ["consumer_electronics", "Consumer Electronics"],
  ["electronics_accessories", "Electronics Accessories"],
  ["grocery_gourmet", "Grocery"],
  ["office_products", "Office Products"],
  ["pet_products", "Pet Products"],
  ["sports_outdoors", "Sports"],
  ["tools_home_improvement", "Tools"],
  ["toys_games", "Toys"],
  ["other", "Everything else"]
] as const;

const shippingMethods: Array<{ value: ShippingMethod; label: string; short: string }> = [
  { value: "O", label: "海运", short: "Sea" },
  { value: "A", label: "空运", short: "Air" },
  { value: "S", label: "国际快递", short: "Express" }
];

const defaultForm = {
  marketplace: "AU",
  fulfillment_method: "FBA" as FulfillmentMethod,
  sku: "",
  product_name: "",
  sale_count: "" as NumberValue,
  listing_currency: "AUD",
  cost_currency: "CNY",
  exchange_rate_to_cost_currency: "" as NumberValue,
  selling_price: "" as NumberValue,
  shipping_income: "" as NumberValue,
  dimensions: { length_cm: "" as NumberValue, width_cm: "" as NumberValue, height_cm: "" as NumberValue, weight_g: "" as NumberValue },
  costs: {
    product_purchase_cost: "" as NumberValue,
    first_freight: "" as NumberValue,
    other_purchase_cost: "" as NumberValue,
    tariff: "" as NumberValue,
    tariff_unit: "percent" as const,
    tax_rate: "" as NumberValue,
    prices_include_tax: false,
    tax_on_shipping: false
  },
  inbound_shipping: {
    mode: "manual" as ShippingMode,
    method: "O" as ShippingMethod,
    conversion_ratio: "" as NumberValue,
    manual_first_freight: "" as NumberValue
  },
  outbound_shipping: {
    mode: "auto" as ShippingMode,
    manual_fba_fulfillment_fee: "" as NumberValue
  },
  marketing: { advertising_ratio: "" as NumberValue, promotion_ratio: "" as NumberValue, external_marketing_ratio: "" as NumberValue },
  returns: {
    return_total_quantity: "" as NumberValue,
    return_resalable_quantity: "" as NumberValue,
    return_rate_threshold: "" as NumberValue,
    return_processing_fee: "" as NumberValue
  },
  amazon_fees: {
    product_category: "",
    referral_fee_override: "" as NumberValue,
    fba_fulfillment_fee_override: "" as NumberValue,
    fbm_seller_delivery_fee: "" as NumberValue,
    fbm_storage_fee: "" as NumberValue,
    storage_months: "" as NumberValue,
    inventory_age_days: "" as NumberValue
  },
  flags: {
    is_apparel: false,
    contains_battery: false,
    is_tv: false,
    is_meltable_or_frozen: false,
    is_low_price_program: false
  }
};

type FormState = typeof defaultForm;

function App() {
  const [form, setForm] = React.useState<FormState>(defaultForm);
  const [result, setResult] = React.useState<CalculationResult | null>(null);
  const [shippingPreview, setShippingPreview] = React.useState<ShippingEstimate | null>(null);
  const [scenarios, setScenarios] = React.useState<ScenarioItem[]>([]);
  const [status, setStatus] = React.useState<"idle" | "loading" | "error">("idle");
  const [message, setMessage] = React.useState("");

  const update = React.useCallback((path: string, value: unknown) => {
    setForm((current) => {
      const next = structuredClone(current);
      const parts = path.split(".");
      let target: Record<string, unknown> = next as unknown as Record<string, unknown>;
      for (const part of parts.slice(0, -1)) target = target[part] as Record<string, unknown>;
      target[parts[parts.length - 1]] = value;
      return next;
    });
    setResult(null);
    setScenarios([]);
    setMessage("");
    setStatus("idle");
  }, []);

  const calculate = React.useCallback(async () => {
    const payload = buildProfitPayload(form);
    if (!payload) {
      setStatus("idle");
      setMessage("请先填写售价、销量、汇率、尺寸与重量。");
      return;
    }

    setStatus("loading");
    setMessage("");
    try {
      const body = await postApi<CalculationResult>("/api/v1/profit/calculate", payload);
      setResult(body);
      if (body.shipping_estimate) setShippingPreview(body.shipping_estimate);

      const prices = [payload.selling_price * 0.9, payload.selling_price, payload.selling_price * 1.1].map((item) =>
        Number(item.toFixed(2))
      );
      const adRatio = payload.marketing.advertising_ratio;
      const scenarioBody = await postApi<{ items: ScenarioItem[] }>("/api/v1/profit/scenarios", {
        base: payload,
        selling_prices: prices,
        advertising_ratios: [0, adRatio, Number((adRatio + 0.05).toFixed(4))]
      });
      setScenarios(scenarioBody.items);
      setStatus("idle");
    } catch (error) {
      setStatus("error");
      setMessage(error instanceof Error ? error.message : "计算失败");
    }
  }, [form]);

  React.useEffect(() => {
    if (form.inbound_shipping.mode !== "auto" || !hasInboundEstimateInputs(form)) {
      setShippingPreview(null);
      return;
    }

    const controller = new AbortController();
    const handle = window.setTimeout(async () => {
      try {
        const estimate = await postApi<ShippingEstimate>(
          "/api/v1/shipping/inbound-estimate",
          buildInboundEstimatePayload(form),
          controller.signal
        );
        setShippingPreview(estimate);
      } catch {
        if (!controller.signal.aborted) setShippingPreview(null);
      }
    }, 220);

    return () => {
      controller.abort();
      window.clearTimeout(handle);
    };
  }, [
    form.dimensions.height_cm,
    form.dimensions.length_cm,
    form.dimensions.weight_g,
    form.dimensions.width_cm,
    form.inbound_shipping.conversion_ratio,
    form.inbound_shipping.method,
    form.inbound_shipping.mode,
    form.sale_count
  ]);

  const offPeak = result?.results.find((item) => item.season === "off_peak");
  const peak = result?.results.find((item) => item.season === "peak");
  const effectiveShipping = result?.shipping_estimate || shippingPreview;
  const manualFirstFreight = numberOrNull(form.inbound_shipping.manual_first_freight);
  const costFirstFreight = numberOrNull(form.costs.first_freight);
  const effectiveFirstFreight =
    form.inbound_shipping.mode === "auto"
      ? effectiveShipping?.first_freight_cny_per_unit
      : manualFirstFreight ?? costFirstFreight ?? undefined;
  const fbaTailFee = result?.fba_fee_estimate?.fulfillment_fee_per_unit;
  const costData = result
    ? [
        { name: "商品", value: result.product_cost.total, color: "#0f766e" },
        { name: "推广", value: result.marketing_cost.total, color: "#b45309" },
        { name: "Amazon", value: result.amazon_fee.total, color: "#2563eb" },
        { name: "售后", value: result.after_sale_cost.total, color: "#be123c" }
      ]
    : [];

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <div className="eyebrow">Amazon AU · {result?.fee_rule_version || "待输入"}</div>
          <h1>FBA 利润计算器</h1>
        </div>
        <div className="toolbar">
          <button className="icon-button" title="计算" disabled={status === "loading"} onClick={() => void calculate()}>
            <RefreshCcw size={18} />
          </button>
          <button className="icon-button" title="复制结果 JSON" disabled={!result} onClick={() => copyResult(result)}>
            <Copy size={18} />
          </button>
          <button className="icon-button" title="保存快照" disabled={status === "loading"} onClick={() => void saveSnapshot(form, setMessage)}>
            <Save size={18} />
          </button>
        </div>
      </header>

      <main className="workspace">
        <section className="input-panel" aria-label="输入参数">
          <PanelTitle icon={<Calculator size={18} />} title="输入" />
          <div className="segmented">
            {(["FBA", "FBM"] as const).map((method) => (
              <button
                key={method}
                className={form.fulfillment_method === method ? "active" : ""}
                onClick={() => update("fulfillment_method", method)}
              >
                {method}
              </button>
            ))}
          </div>

          <FieldGrid>
            <NumberField label="售价 AUD" value={form.selling_price} onChange={(value) => update("selling_price", value)} />
            <NumberField label="买家运费收入 AUD" value={form.shipping_income} onChange={(value) => update("shipping_income", value)} />
            <NumberField
              label="销量"
              value={form.sale_count}
              onChange={(value) => update("sale_count", value === "" ? "" : Math.max(1, Math.round(value)))}
            />
            <NumberField
              label="1 AUD = CNY"
              value={form.exchange_rate_to_cost_currency}
              onChange={(value) => update("exchange_rate_to_cost_currency", value)}
            />
          </FieldGrid>

          <SectionTitle title="尺寸与重量" />
          <FieldGrid>
            <NumberField label="长 cm" value={form.dimensions.length_cm} onChange={(value) => update("dimensions.length_cm", value)} />
            <NumberField label="宽 cm" value={form.dimensions.width_cm} onChange={(value) => update("dimensions.width_cm", value)} />
            <NumberField label="高 cm" value={form.dimensions.height_cm} onChange={(value) => update("dimensions.height_cm", value)} />
            <NumberField label="重量 g" value={form.dimensions.weight_g} onChange={(value) => update("dimensions.weight_g", value)} />
          </FieldGrid>

          <SectionTitle title="头程" />
          <div className="shipping-box">
            <div className="mode-row">
              <button
                className={form.inbound_shipping.mode === "auto" ? "active" : ""}
                onClick={() => update("inbound_shipping.mode", "auto")}
              >
                自动
              </button>
              <button
                className={form.inbound_shipping.mode === "manual" ? "active" : ""}
                onClick={() => update("inbound_shipping.mode", "manual")}
              >
                手动
              </button>
            </div>

            {form.inbound_shipping.mode === "auto" ? (
              <>
                <div className="method-row">
                  {shippingMethods.map((method) => (
                    <button
                      key={method.value}
                      className={form.inbound_shipping.method === method.value ? "active" : ""}
                      title={method.short}
                      onClick={() => update("inbound_shipping.method", method.value)}
                    >
                      {method.label}
                    </button>
                  ))}
                </div>
                <FieldGrid>
                  <NumberField
                    label="抛重比"
                    value={form.inbound_shipping.conversion_ratio}
                    onChange={(value) => update("inbound_shipping.conversion_ratio", value)}
                  />
                  <ReadOnlyField label="头程 CNY/件" value={cnyText(effectiveFirstFreight)} />
                </FieldGrid>
                <ShippingFacts estimate={effectiveShipping} />
              </>
            ) : (
              <FieldGrid>
                <NumberField
                  label="头程 CNY/件"
                  value={form.inbound_shipping.manual_first_freight}
                  onChange={(value) => {
                    update("inbound_shipping.manual_first_freight", value);
                    update("costs.first_freight", value);
                  }}
                />
                <ReadOnlyField label="当前使用" value={cnyText(effectiveFirstFreight)} />
              </FieldGrid>
            )}
          </div>

          {form.fulfillment_method === "FBA" ? (
            <>
              <SectionTitle title="尾程 / FBA 配送" />
              <div className="shipping-box">
                <div className="mode-row">
                  <button
                    className={form.outbound_shipping.mode === "auto" ? "active" : ""}
                    onClick={() => {
                      update("outbound_shipping.mode", "auto");
                      update("amazon_fees.fba_fulfillment_fee_override", "");
                    }}
                  >
                    自动
                  </button>
                  <button
                    className={form.outbound_shipping.mode === "manual" ? "active" : ""}
                    onClick={() => update("outbound_shipping.mode", "manual")}
                  >
                    手动
                  </button>
                </div>
                {form.outbound_shipping.mode === "manual" ? (
                  <FieldGrid>
                    <NumberField
                      label="尾程 AUD/件"
                      value={form.outbound_shipping.manual_fba_fulfillment_fee}
                      onChange={(value) => {
                        update("outbound_shipping.manual_fba_fulfillment_fee", value);
                        update("amazon_fees.fba_fulfillment_fee_override", value);
                      }}
                    />
                    <ReadOnlyField label="当前使用" value={audText(numberOrNull(form.outbound_shipping.manual_fba_fulfillment_fee) ?? fbaTailFee)} />
                  </FieldGrid>
                ) : (
                  <FieldGrid>
                    <ReadOnlyField label="自动尾程 AUD/件" value={audText(fbaTailFee)} />
                    <ReadOnlyField label="计费重" value={result?.fba_fee_estimate ? `${result.fba_fee_estimate.billable_weight_g} g` : "-"} />
                  </FieldGrid>
                )}
              </div>
            </>
          ) : null}

          <SectionTitle title="成本与税费" />
          <FieldGrid>
            <NumberField label="采购 CNY/件" value={form.costs.product_purchase_cost} onChange={(value) => update("costs.product_purchase_cost", value)} />
            <NumberField label="其他 CNY/件" value={form.costs.other_purchase_cost} onChange={(value) => update("costs.other_purchase_cost", value)} />
            <NumberField label="关税率" value={form.costs.tariff} step={0.01} onChange={(value) => update("costs.tariff", value)} />
            <NumberField label="GST" value={form.costs.tax_rate} step={0.01} onChange={(value) => update("costs.tax_rate", value)} />
            <SelectField
              label="类目"
              value={form.amazon_fees.product_category}
              options={[{ value: "", label: "" }, ...categories.map(([value, label]) => ({ value, label }))]}
              onChange={(value) => update("amazon_fees.product_category", value)}
            />
            <NumberField
              label="FBM 卖家配送 AUD"
              value={form.amazon_fees.fbm_seller_delivery_fee}
              onChange={(value) => update("amazon_fees.fbm_seller_delivery_fee", value)}
            />
          </FieldGrid>

          <SectionTitle title="推广与售后" />
          <FieldGrid>
            <NumberField label="广告率" value={form.marketing.advertising_ratio} step={0.01} onChange={(value) => update("marketing.advertising_ratio", value)} />
            <NumberField label="促销率" value={form.marketing.promotion_ratio} step={0.01} onChange={(value) => update("marketing.promotion_ratio", value)} />
            <NumberField label="站外率" value={form.marketing.external_marketing_ratio} step={0.01} onChange={(value) => update("marketing.external_marketing_ratio", value)} />
            <NumberField
              label="退货数"
              value={form.returns.return_total_quantity}
              onChange={(value) => update("returns.return_total_quantity", value === "" ? "" : Math.max(0, Math.round(value)))}
            />
            <NumberField
              label="可二售"
              value={form.returns.return_resalable_quantity}
              onChange={(value) => update("returns.return_resalable_quantity", value === "" ? "" : Math.max(0, Math.round(value)))}
            />
            <NumberField label="仓储月数" value={form.amazon_fees.storage_months} step={0.5} onChange={(value) => update("amazon_fees.storage_months", value)} />
          </FieldGrid>

          <div className="toggle-grid">
            <Toggle label="低价 FBA" checked={form.flags.is_low_price_program} onChange={(value) => update("flags.is_low_price_program", value)} />
            <Toggle label="服装/鞋包" checked={form.flags.is_apparel} onChange={(value) => update("flags.is_apparel", value)} />
            <Toggle label="价格含 GST" checked={form.costs.prices_include_tax} onChange={(value) => update("costs.prices_include_tax", value)} />
          </div>
        </section>

        <section className="result-panel" aria-label="计算结果">
          <PanelTitle icon={<TrendingUp size={18} />} title="结果" />
          {status === "error" && <div className="alert">{message}</div>}
          {message && status !== "error" && <div className="notice">{message}</div>}

          <div className="metrics">
            <Metric label="淡季净利润" value={audText(offPeak?.net_profit)} accent="teal" sub={`利润率 ${percentText(offPeak?.profit_margin)}`} />
            <Metric label="旺季净利润" value={audText(peak?.net_profit)} accent="amber" sub={`利润率 ${percentText(peak?.profit_margin)}`} />
            <Metric label="ROI" value={percentText(offPeak?.roi)} accent="rose" sub={`回本价 ${audText(offPeak?.break_even_price)}`} />
          </div>

          <div className="facts-grid">
            <Fact icon={<PackageCheck size={16} />} label="FBA 分段" value={result?.fba_fee_estimate?.size_tier_label || "-"} />
            <Fact icon={<Activity size={16} />} label="FBA 计费重" value={result?.fba_fee_estimate ? `${result.fba_fee_estimate.billable_weight_g} g` : "-"} />
            <Fact icon={<Ship size={16} />} label="头程/件" value={cnyText(effectiveFirstFreight)} />
            <Fact icon={<Database size={16} />} label="尾程/件" value={audText(fbaTailFee)} />
          </div>

          <div className="detail-strip">
            <DetailItem label="销售收入" value={audText(result?.income.total)} />
            <DetailItem label="商品成本" value={audText(result?.product_cost.total)} />
            <DetailItem label="Amazon 费用" value={audText(result?.amazon_fee.total)} />
            <DetailItem label="售后成本" value={audText(result?.after_sale_cost.total)} />
          </div>

          <div className="chart-block">
            <h2>成本构成</h2>
            <ResponsiveContainer width="100%" height={230}>
              <BarChart data={costData}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" />
                <YAxis />
                <Tooltip formatter={(value) => audText(Number(value))} />
                <Bar dataKey="value" radius={[4, 4, 0, 0]} isAnimationActive={false}>
                  {costData.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="chart-block">
            <h2>价格 / 广告敏感性</h2>
            <ResponsiveContainer width="100%" height={230}>
              <LineChart data={scenarios.map((item) => ({ ...item, ad: `${Math.round(item.advertising_ratio * 100)}%` }))}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="selling_price" />
                <YAxis />
                <Tooltip formatter={(value) => audText(Number(value))} labelFormatter={(value) => `售价 ${audText(Number(value))}`} />
                <Legend />
                <Line type="monotone" dataKey="off_peak_profit" name="淡季利润" stroke="#0f766e" strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
                <Line type="monotone" dataKey="peak_profit" name="旺季利润" stroke="#b45309" strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>

          {result?.warnings?.length ? (
            <div className="warning-list">
              {result.warnings.map((item) => (
                <div key={item}>{item}</div>
              ))}
            </div>
          ) : null}
        </section>
      </main>
    </div>
  );
}

function ShippingFacts({ estimate }: { estimate: ShippingEstimate | null }) {
  return (
    <div className="shipping-facts">
      <MiniFact label="实重" value={estimate ? `${numberText(estimate.actual_weight_kg, 3)} kg` : "-"} />
      <MiniFact label="体积重" value={estimate ? `${numberText(estimate.volume_weight_kg, 2)} kg` : "-"} />
      <MiniFact label="计费重/件" value={estimate ? `${numberText(estimate.chargeable_weight_kg_per_unit, 2)} kg` : "-"} />
      <MiniFact label="总计费重" value={estimate ? `${numberText(estimate.chargeable_weight_kg_total, 2)} kg` : "-"} />
      <MiniFact label="单价" value={estimate ? `${cnyText(estimate.unit_price_cny_per_kg)}/kg` : "-"} />
      <MiniFact label="总头程" value={estimate ? cnyText(estimate.first_freight_cny_total) : "-"} />
    </div>
  );
}

function PanelTitle({ icon, title }: { icon: React.ReactNode; title: string }) {
  return (
    <div className="panel-title">
      {icon}
      <span>{title}</span>
    </div>
  );
}

function SectionTitle({ title }: { title: string }) {
  return <h2 className="section-title">{title}</h2>;
}

function FieldGrid({ children }: { children: React.ReactNode }) {
  return <div className="field-grid">{children}</div>;
}

function NumberField({
  label,
  value,
  onChange,
  step = 1
}: {
  label: string;
  value: NumberValue;
  step?: number;
  onChange: (value: NumberValue) => void;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      <input
        type="number"
        step={step}
        value={value}
        onChange={(event) => {
          const raw = event.target.value;
          onChange(raw === "" ? "" : Number(raw));
        }}
      />
    </label>
  );
}

function ReadOnlyField({ label, value }: { label: string; value: string }) {
  return (
    <div className="field readonly-field">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function SelectField({
  label,
  value,
  options,
  onChange
}: {
  label: string;
  value: string;
  options: Array<{ value: string; label: string }>;
  onChange: (value: string) => void;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {options.map((option) => (
          <option key={option.value || "empty"} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (value: boolean) => void }) {
  return (
    <label className="toggle">
      <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

function Metric({ label, value, sub, accent }: { label: string; value: string; sub: string; accent: "teal" | "amber" | "rose" }) {
  return (
    <div className={`metric ${accent}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{sub}</small>
    </div>
  );
}

function Fact({ icon, label, value }: { icon: React.ReactNode; label: string; value: string }) {
  return (
    <div className="fact">
      <div>
        {icon}
        <span>{label}</span>
      </div>
      <strong>{value}</strong>
    </div>
  );
}

function MiniFact({ label, value }: { label: string; value: string }) {
  return (
    <div className="mini-fact">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function DetailItem({ label, value }: { label: string; value: string }) {
  return (
    <div className="detail-item">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function buildProfitPayload(form: FormState): ProfitPayload | null {
  const sellingPrice = positiveNumberOrNull(form.selling_price);
  const saleCount = positiveNumberOrNull(form.sale_count);
  const exchangeRate = positiveNumberOrNull(form.exchange_rate_to_cost_currency);
  const length = positiveNumberOrNull(form.dimensions.length_cm);
  const width = positiveNumberOrNull(form.dimensions.width_cm);
  const height = positiveNumberOrNull(form.dimensions.height_cm);
  const weight = positiveNumberOrNull(form.dimensions.weight_g);

  if (!sellingPrice || !saleCount || !exchangeRate || !length || !width || !height || !weight) return null;

  const manualFirstFreight = numberOrNull(form.inbound_shipping.manual_first_freight);
  const firstFreight = form.inbound_shipping.mode === "manual" ? manualFirstFreight ?? 0 : numberOrNull(form.costs.first_freight) ?? 0;
  const totalReturns = Math.max(0, Math.round(numberOrNull(form.returns.return_total_quantity) ?? 0));
  const resalableReturns = Math.min(totalReturns, Math.max(0, Math.round(numberOrNull(form.returns.return_resalable_quantity) ?? 0)));
  const manualFbaFee = form.outbound_shipping.mode === "manual" ? numberOrNull(form.outbound_shipping.manual_fba_fulfillment_fee) : null;

  return {
    marketplace: "AU",
    fulfillment_method: form.fulfillment_method,
    sku: form.sku.trim() || null,
    product_name: form.product_name.trim() || null,
    sale_count: Math.max(1, Math.round(saleCount)),
    listing_currency: "AUD",
    cost_currency: "CNY",
    exchange_rate_to_cost_currency: exchangeRate,
    selling_price: sellingPrice,
    shipping_income: numberOrNull(form.shipping_income) ?? 0,
    dimensions: { length_cm: length, width_cm: width, height_cm: height, weight_g: weight },
    costs: {
      product_purchase_cost: numberOrNull(form.costs.product_purchase_cost) ?? 0,
      first_freight: firstFreight,
      other_purchase_cost: numberOrNull(form.costs.other_purchase_cost) ?? 0,
      tariff: numberOrNull(form.costs.tariff) ?? 0,
      tariff_unit: "percent",
      tax_rate: numberOrNull(form.costs.tax_rate) ?? 0,
      prices_include_tax: form.costs.prices_include_tax,
      tax_on_shipping: form.costs.tax_on_shipping
    },
    inbound_shipping: {
      mode: form.inbound_shipping.mode,
      method: form.inbound_shipping.method,
      conversion_ratio: positiveNumberOrNull(form.inbound_shipping.conversion_ratio) ?? 5000,
      manual_first_freight: form.inbound_shipping.mode === "manual" ? manualFirstFreight : null
    },
    marketing: {
      advertising_ratio: numberOrNull(form.marketing.advertising_ratio) ?? 0,
      promotion_ratio: numberOrNull(form.marketing.promotion_ratio) ?? 0,
      external_marketing_ratio: numberOrNull(form.marketing.external_marketing_ratio) ?? 0
    },
    returns: {
      return_total_quantity: totalReturns,
      return_resalable_quantity: resalableReturns,
      return_rate_threshold: numberOrNull(form.returns.return_rate_threshold) ?? 0,
      return_processing_fee: numberOrNull(form.returns.return_processing_fee) ?? 0
    },
    amazon_fees: {
      product_category: form.amazon_fees.product_category || "other",
      referral_fee_override: numberOrNull(form.amazon_fees.referral_fee_override),
      fba_fulfillment_fee_override: manualFbaFee,
      fbm_seller_delivery_fee: numberOrNull(form.amazon_fees.fbm_seller_delivery_fee) ?? 0,
      fbm_storage_fee: numberOrNull(form.amazon_fees.fbm_storage_fee) ?? 0,
      storage_months: numberOrNull(form.amazon_fees.storage_months) ?? 0,
      inventory_age_days: numberOrNull(form.amazon_fees.inventory_age_days)
    },
    flags: form.flags
  };
}

function hasInboundEstimateInputs(form: FormState) {
  return Boolean(
    positiveNumberOrNull(form.sale_count) &&
      positiveNumberOrNull(form.dimensions.length_cm) &&
      positiveNumberOrNull(form.dimensions.width_cm) &&
      positiveNumberOrNull(form.dimensions.height_cm) &&
      positiveNumberOrNull(form.dimensions.weight_g) &&
      positiveNumberOrNull(form.inbound_shipping.conversion_ratio)
  );
}

function buildInboundEstimatePayload(form: FormState) {
  return {
    marketplace: "AU",
    dimensions: {
      length_cm: positiveNumberOrNull(form.dimensions.length_cm),
      width_cm: positiveNumberOrNull(form.dimensions.width_cm),
      height_cm: positiveNumberOrNull(form.dimensions.height_cm),
      weight_g: positiveNumberOrNull(form.dimensions.weight_g)
    },
    sale_count: Math.max(1, Math.round(positiveNumberOrNull(form.sale_count) || 1)),
    method: form.inbound_shipping.method,
    conversion_ratio: positiveNumberOrNull(form.inbound_shipping.conversion_ratio)
  };
}

function numberOrNull(value: NumberValue | null | undefined) {
  if (value === "" || value === null || value === undefined) return null;
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric : null;
}

function positiveNumberOrNull(value: NumberValue | null | undefined) {
  const numeric = numberOrNull(value);
  return numeric !== null && numeric > 0 ? numeric : null;
}

function audText(value?: number | null) {
  if (value === undefined || value === null || Number.isNaN(value)) return "-";
  return new Intl.NumberFormat("en-AU", { style: "currency", currency: "AUD", maximumFractionDigits: 2 }).format(value);
}

function cnyText(value?: number | null) {
  if (value === undefined || value === null || Number.isNaN(value)) return "-";
  return new Intl.NumberFormat("zh-CN", { style: "currency", currency: "CNY", maximumFractionDigits: 2 }).format(value);
}

function numberText(value: number, digits = 2) {
  return new Intl.NumberFormat("zh-CN", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value);
}

function percentText(value?: number | null) {
  if (value === undefined || value === null || Number.isNaN(value)) return "-";
  return `${(value * 100).toFixed(1)}%`;
}

function copyResult(result: CalculationResult | null) {
  if (!result) return;
  void navigator.clipboard.writeText(JSON.stringify(result, null, 2));
}

async function saveSnapshot(form: FormState, setMessage: (message: string) => void) {
  const input = buildProfitPayload(form);
  if (!input) {
    setMessage("请先填写售价、销量、汇率、尺寸与重量。");
    return;
  }

  try {
    const body = await postApi<{ calculation_id: string }>("/api/v1/calculations", {
      input,
      source_module: "debug-frontend",
      operator: "frontend",
      note: "AU FBA 调试台保存"
    });
    setMessage(`已保存 ${body.calculation_id}`);
  } catch (error) {
    setMessage(error instanceof Error ? error.message : "保存失败");
  }
}

async function postApi<T>(url: string, payload: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal
  });
  const body = await response.json();
  if (!response.ok || !body.success) throw new Error(body.error?.message || "请求失败");
  return body.data as T;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
