from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from pydantic import ValidationError

from ai_plan_app.core.schemas import AIPlanOutput, PlanOutput, UpstreamBatch, UpstreamCandidate
from ai_plan_app.core.settings import openai_api_key, openai_base_url, openai_model, openai_response_format


PROMPT_VERSION = "jingpu_ai_plan_v1"


@dataclass(slots=True)
class AIPlanResult:
    output: AIPlanOutput
    raw_output: dict[str, Any]


class RuleMockAIPlanAdapter:
    adapter_name = "AIPlanAdapter.rule_mock"

    def generate_plans(
        self,
        *,
        candidate: UpstreamCandidate,
        batch: UpstreamBatch,
        prompt_version: str = PROMPT_VERSION,
        retry_source_plan: dict[str, Any] | None = None,
    ) -> AIPlanResult:
        currency = currency_for_site(batch.site_code, candidate.competitor_currency)
        competitor_pcs = candidate.competitor_pcs_count or infer_pcs(candidate.competitor_title)
        target_pcs = [normalized_pcs(retry_source_plan["our_pcs_count"])] if retry_source_plan else suggested_pcs(competitor_pcs)
        purchase_tag = estimate_purchase_tag(candidate)
        weight_tag = estimate_weight_tag(candidate)
        volume_tag = estimate_volume_tag(candidate)
        core = product_core_words(candidate.competitor_title)
        attribute = product_attribute(candidate.competitor_title)

        plan_options: list[PlanOutput] = []
        for pcs in target_pcs:
            price = suggested_price(candidate.competitor_price, competitor_currency=candidate.competitor_currency, target_currency=currency, pcs=pcs, competitor_pcs=competitor_pcs)
            sku = build_sku(batch.owner_initials, core, attribute, pcs)
            product_name = build_product_name(batch.owner_name, core, attribute, pcs)
            plan_options.append(
                PlanOutput(
                    our_pcs_count=pcs,
                    our_listing_price=price,
                    our_listing_currency=currency,
                    sku_draft=sku,
                    product_name_draft=product_name,
                    competitor_pcs_count_snapshot=competitor_pcs,
                    estimated_purchase_price_tag=purchase_tag,
                    estimated_weight_tag=weight_tag,
                    estimated_volume_tag=volume_tag,
                    ai_recommendation_reason=recommend_reason(candidate, purchase_tag, weight_tag, volume_tag),
                    ai_risk_reason=risk_reason(candidate, purchase_tag, weight_tag, volume_tag),
                )
            )

        output = AIPlanOutput(plans=plan_options, reject_reason=None if any_plan_passes(plan_options) else "采购价、重量或体积重存在差标签，建议排除或人工复核")
        return AIPlanResult(output=output, raw_output={"prompt_version": prompt_version, "plans": [plan.model_dump() for plan in output.plans], "reject_reason": output.reject_reason})


class OpenAICompatibleAIPlanAdapter:
    adapter_name = "AIPlanAdapter.openai_compatible"

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        system_prompt_text: str | None = None,
    ) -> None:
        self.base_url = (base_url or openai_base_url()).rstrip("/")
        self.api_key = api_key if api_key is not None else openai_api_key()
        self.model = model or openai_model()
        self.system_prompt_text = system_prompt_text or default_system_prompt()
        self.response_format = openai_response_format()

    def generate_plans(
        self,
        *,
        candidate: UpstreamCandidate,
        batch: UpstreamBatch,
        prompt_version: str = PROMPT_VERSION,
        retry_source_plan: dict[str, Any] | None = None,
    ) -> AIPlanResult:
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY 未配置")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.system_prompt_text},
                {"role": "user", "content": json.dumps(prompt_input(candidate, batch, prompt_version, retry_source_plan=retry_source_plan), ensure_ascii=False)},
            ],
            "temperature": 0.2,
            "max_tokens": 1600,
        }
        if self.response_format == "json_object":
            payload["response_format"] = {"type": "json_object"}
        response = self._post_json("/chat/completions", payload)
        content = response.get("choices", [{}])[0].get("message", {}).get("content", "")
        parsed = repair_mojibake(parse_json_content(content))
        try:
            output = AIPlanOutput(**parsed)
        except ValidationError as exc:
            raise RuntimeError(f"AI输出JSON Schema不合格：{exc}") from exc
        return AIPlanResult(
            output=output,
            raw_output={
                "prompt_version": prompt_version,
                "raw_content": content,
                "parsed": parsed,
                "model": self.model,
                "response_format": payload.get("response_format"),
                "retry_source_plan": retry_source_plan,
            },
        )

    def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = self.base_url + path
        try:
            response = httpx.post(
                url,
                json=payload,
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                timeout=90,
                trust_env=False,
            )
        except httpx.TimeoutException as exc:
            raise RuntimeError(f"AI接口请求超时：{url}，model={payload.get('model')}") from exc
        except httpx.HTTPError as exc:
            raise RuntimeError(f"AI接口连接失败：{exc}") from exc
        body = response.text
        if response.status_code >= 400:
            raise RuntimeError(f"AI接口请求失败：HTTP {response.status_code}，{body[:500]}")
        try:
            return response.json()
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"AI接口返回不是JSON：{body[:500]}") from exc


def parse_json_content(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise RuntimeError(f"AI输出不是合法JSON：{content[:500]}") from exc
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise RuntimeError("AI输出JSON根节点必须是对象")
    return data


def repair_mojibake(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: repair_mojibake(item) for key, item in value.items()}
    if isinstance(value, list):
        return [repair_mojibake(item) for item in value]
    if not isinstance(value, str):
        return value
    if not any(marker in value for marker in ("Ã", "Â", "å", "ç", "é")):
        return value
    try:
        repaired = value.encode("latin1").decode("utf-8")
    except UnicodeError:
        return value
    return repaired if _looks_more_readable(repaired, value) else value


def _looks_more_readable(repaired: str, original: str) -> bool:
    repaired_cjk = sum(1 for char in repaired if "\u4e00" <= char <= "\u9fff")
    original_cjk = sum(1 for char in original if "\u4e00" <= char <= "\u9fff")
    return repaired_cjk > original_cjk


def default_system_prompt() -> str:
    return """
你是精铺电商的AI筛选与定方案模块。你只输出合法JSON，不要输出Markdown、解释文字或代码块。

任务：根据真实候选品和批次信息生成0到1条ProductPlan。

业务规则：
1. 预估1688采购价小于等于5人民币，estimated_purchase_price_tag=excellent；大于5且小于等于10为good；大于10为bad。
2. 预估重量50g内，estimated_weight_tag=excellent；大于50g且小于等于100g为good；大于100g为bad。
3. 预估打包长宽高乘积小于等于200cm3，estimated_volume_tag=excellent；大于200且小于等于1000为good；大于1000为bad。
4. 每个候选品最多输出1条方案。竞品是多pcs时，默认优先输出1pc方案；只有你认为2pcs明显更适合时才输出2pcs，但不能同时输出1pc和2pcs。
5. 如果我们的pcs数少于竞品，定价可比竞品目标币种换算价低1到3个货币单位。
6. 定价要贴近常见购买价位，例如4.99、5.99、6.99、7.99、8.99、9.99、10.99、12.99、14.99、16.99、19.99、23.99、29.99。
7. SKU格式：姓名缩写大写-英文核心词-关键属性-数量。只能包含英文、数字、英文短横线，不超过40字符，数量放末尾，如AX-Garden-Flag-Black-1pc。
8. product_name_draft格式：负责人姓名-中文或简短产品名-关键属性-数量。
9. 数据库存英文标签：excellent/good/bad，不要输出优/良/差。
10. 任意标签为bad时仍可输出方案，但要在ai_risk_reason里说明风险。
11. SKU必须使用输入 batch.owner_initials 作为最前缀，不能自己编造负责人缩写。
12. product_name_draft必须使用输入 batch.owner_name 作为最前缀，不能自己编造负责人姓名。
13. 竞品ASIN来自输入 candidate.competitor_asin，输出方案本身不需要编造ASIN，系统会在ProductPlan响应中带出。

格式要求：
1. 只返回一个合法JSON对象。
2. 不要返回Markdown、代码块、解释文字、注释或JSON之外的任何字符。
3. 顶层JSON只能包含plans和reject_reason。
4. plans数组最多包含1个对象；如果不推荐该候选品，plans返回空数组并填写reject_reason。
5. plans中每个对象只能包含下方示例里的字段名。

输出JSON Schema：
{
  "plans": [
    {
      "our_pcs_count": "1pc",
      "our_listing_price": 9.99,
      "our_listing_currency": "USD",
      "sku_draft": "AX-Garden-Flag-Black-1pc",
      "product_name_draft": "阿星-花园旗-黑色-1pc",
      "competitor_pcs_count_snapshot": "2pcs",
      "estimated_purchase_price_tag": "excellent",
      "estimated_weight_tag": "good",
      "estimated_volume_tag": "good",
      "ai_recommendation_reason": "给人工看的推荐理由",
      "ai_risk_reason": "给人工看的风险提示"
    }
  ],
  "reject_reason": null
}
""".strip()


def prompt_input(candidate: UpstreamCandidate, batch: UpstreamBatch, prompt_version: str, *, retry_source_plan: dict[str, Any] | None = None) -> dict[str, Any]:
    raw = candidate.raw_payload or {}
    candidate_payload = candidate.model_dump(exclude={"raw_payload"})
    candidate_payload["source_hints"] = {
        "rating": raw.get("rating"),
        "review_count": raw.get("reviews"),
        "seller_name": raw.get("sellerName"),
        "seller_type": raw.get("sellerType"),
        "seller_nation": raw.get("sellerNation"),
        "listing_age_days": raw.get("availableDays"),
        "dimensions": raw.get("dimensionsTag") or raw.get("dimensions"),
        "package_dimensions": raw.get("pkgDimensionsTag") or raw.get("pkgDimensions"),
        "package_weight": raw.get("pkgWeightTag") or raw.get("pkgWeight"),
        "package_volume_weight_g": raw.get("pkgVolumeWeights"),
        "variation_sku": raw.get("sku"),
        "amazon_choice": raw.get("amazonChoice"),
        "best_seller": raw.get("bestSeller"),
        "new_release": raw.get("newRelease"),
    }
    batch_payload = {
        "batch_id": batch.batch_id,
        "site_code": batch.site_code,
        "store_name": batch.store_name,
        "brand_name": batch.brand_name,
        "owner_name": batch.owner_name,
        "owner_initials": batch.owner_initials,
    }
    payload: dict[str, Any] = {
        "prompt_version": prompt_version,
        "task": {
            "mode": "generate_candidate_product_plan",
            "max_plans": 1,
            "instruction": "只输出0到1条plans；同一个候选品不要同时输出多个pcs或多个属性变体方案。",
        },
        "batch": batch_payload,
        "candidate": candidate_payload,
        "target_currency": currency_for_site(batch.site_code, candidate.competitor_currency),
        "allowed_tags": ["excellent", "good", "bad"],
    }
    if retry_source_plan:
        payload["task"] = {
            "mode": "retry_single_product_plan",
            "instruction": "这是对一个已存在ProductPlan的行级重试。只输出1条plans，并且必须保持同一个candidate、同一个ASIN、同一个our_pcs_count、同一个our_listing_currency。可以优化SKU、品名、定价、推荐理由和风险理由，但不能把1pc改成2pcs，也不能把2pcs改成1pc。",
            "required_our_pcs_count": normalized_pcs(str(retry_source_plan.get("our_pcs_count") or "1pc")),
            "required_currency": str(retry_source_plan.get("our_listing_currency") or currency_for_site(batch.site_code, candidate.competitor_currency)).upper(),
            "retry_source_plan": retry_source_plan,
        }
    return payload


def currency_for_site(site_code: str, fallback: str | None) -> str:
    mapping = {
        "US": "USD",
        "COM": "USD",
        "AU": "AUD",
        "UK": "GBP",
        "GB": "GBP",
        "CA": "CAD",
        "DE": "EUR",
        "FR": "EUR",
        "IT": "EUR",
        "ES": "EUR",
        "JP": "JPY",
        "MX": "MXN",
    }
    return mapping.get(site_code.upper(), (fallback or "USD").upper())


def infer_pcs(title: str) -> str:
    match = re.search(r"(\d+)\s*(?:pcs|pc|pack|packs|piece|pieces|set|sets|pair|pairs)\b", title, flags=re.IGNORECASE)
    if match:
        amount = int(match.group(1))
        return f"{amount}pc" if amount == 1 else f"{amount}pcs"
    return "1pc"


def normalized_pcs(value: str) -> str:
    match = re.search(r"\d+", value)
    amount = int(match.group(0)) if match else 1
    return f"{amount}pc" if amount == 1 else f"{amount}pcs"


def suggested_pcs(competitor_pcs: str) -> list[str]:
    return ["1pc"]


def pcs_amount(value: str | None) -> int:
    if not value:
        return 1
    match = re.search(r"\d+", value)
    return int(match.group(0)) if match else 1


def estimate_purchase_tag(candidate: UpstreamCandidate) -> str:
    price = candidate.competitor_price or 0
    if price <= 10:
        return "excellent"
    if price <= 20:
        return "good"
    return "bad"


def estimate_weight_tag(candidate: UpstreamCandidate) -> str:
    weight = candidate.package_weight_g
    if weight is None:
        return "good"
    if weight <= 50:
        return "excellent"
    if weight <= 100:
        return "good"
    return "bad"


def estimate_volume_tag(candidate: UpstreamCandidate) -> str:
    raw = candidate.raw_payload or {}
    volume_weight = number_or_none(raw.get("pkgVolumeWeights"))
    if volume_weight is None:
        return "good"
    if volume_weight <= 50:
        return "excellent"
    if volume_weight <= 200:
        return "good"
    return "bad"


def product_core_words(title: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9 ]+", " ", title)
    stop = {"and", "with", "for", "the", "of", "in", "on", "outdoor", "heavy", "duty", "new"}
    words = [word.title() for word in cleaned.split() if len(word) > 2 and word.lower() not in stop]
    selected = words[:2] or ["Product"]
    return "-".join(selected)


def product_attribute(title: str) -> str:
    lowered = title.lower()
    for color in ("black", "white", "red", "blue", "green", "silver", "gold", "clear"):
        if color in lowered:
            return color.title()
    return "Standard"


def suggested_price(price: float | None, *, competitor_currency: str | None, target_currency: str, pcs: str, competitor_pcs: str) -> float:
    base = convert_currency(price or 9.99, competitor_currency or target_currency, target_currency)
    if pcs_amount(pcs) < pcs_amount(competitor_pcs):
        base = max(4.99, base - 2)
    return charm_price(base)


def convert_currency(value: float, source: str, target: str) -> float:
    rates_to_usd = {"USD": 1, "AUD": 0.66, "GBP": 1.27, "CAD": 0.73, "EUR": 1.08, "JPY": 0.0064, "MXN": 0.055}
    source_rate = rates_to_usd.get(source.upper(), 1)
    target_rate = rates_to_usd.get(target.upper(), 1)
    return value * source_rate / target_rate


def charm_price(value: float) -> float:
    anchors = [4.99, 5.99, 6.99, 7.99, 8.99, 9.99, 10.99, 11.99, 12.99, 14.99, 15.99, 16.99, 17.99, 18.99, 19.99, 21.99, 23.99, 24.99, 29.99]
    return min(anchors, key=lambda item: abs(item - value))


def build_sku(owner_initials: str, core: str, attribute: str, pcs: str) -> str:
    raw = f"{owner_initials.upper()}-{core}-{attribute}-{pcs}"
    return re.sub(r"[^A-Za-z0-9-]", "", raw)[:40].strip("-")


def build_product_name(owner_name: str, core: str, attribute: str, pcs: str) -> str:
    chinese_core = core.replace("-", "")
    return f"{owner_name}-{chinese_core}-{attribute}-{pcs}"


def recommend_reason(candidate: UpstreamCandidate, purchase_tag: str, weight_tag: str, volume_tag: str) -> str:
    return f"基于真实候选品数据生成：月销量{candidate.monthly_sales or '未知'}，BSR增长率{candidate.competitor_bsr_growth_rate or '未知'}，采购价/重量/体积重标签为{purchase_tag}/{weight_tag}/{volume_tag}。"


def risk_reason(candidate: UpstreamCandidate, purchase_tag: str, weight_tag: str, volume_tag: str) -> str:
    bad_tags = [name for name, tag in (("采购价", purchase_tag), ("重量", weight_tag), ("体积重", volume_tag)) if tag == "bad"]
    notes = []
    if bad_tags:
        notes.append("存在差标签：" + "、".join(bad_tags))
    if not candidate.competitor_bullet_points:
        notes.append("缺少五点描述，规格判断置信度偏低")
    return "；".join(notes) or "未发现明显方案风险，仍需后续货源与利润模块复核"


def any_plan_passes(plans: list[PlanOutput]) -> bool:
    return any(
        "bad" not in {plan.estimated_purchase_price_tag, plan.estimated_weight_tag, plan.estimated_volume_tag}
        for plan in plans
    )


def number_or_none(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None

