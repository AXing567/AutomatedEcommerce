from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from compliance_app.core.enums import ComplianceResult, IPRiskLevel
from compliance_app.core.schemas import ComplianceAdapterOutput, RiskCheckRequest
from compliance_app.core.settings import (
    compliance_ai_timeout_seconds,
    compliance_enable_web_search,
    compliance_openai_api_key,
    compliance_openai_api_surface,
    compliance_openai_base_url,
    compliance_openai_model,
    compliance_reasoning_effort,
    compliance_thinking_budget_tokens,
    compliance_thinking_type,
    compliance_web_search_context_size,
    compliance_web_search_max_results,
    compliance_web_search_mode,
    compliance_web_search_provider,
    compliance_web_search_tool_choice,
    compliance_web_search_tool_type,
    compliance_web_search_timeout_seconds,
)
from compliance_app.services.prompts import default_compliance_system_prompt
from compliance_app.services.web_search import WebSearchContext, build_compliance_search_query, create_search_client


@dataclass(slots=True)
class ComplianceSkillResult:
    output: ComplianceAdapterOutput
    raw_output: dict[str, Any]


class RuleMockComplianceSkillAdapter:
    adapter_name = "rule_mock_compliance_skill_adapter"

    protected_brand_terms = {
        "apple",
        "barbie",
        "cocomelon",
        "disney",
        "dyson",
        "harry potter",
        "hello kitty",
        "lego",
        "marvel",
        "mickey",
        "nike",
        "nintendo",
        "pokemon",
        "stanley",
        "star wars",
        "tesla",
    }
    generic_brand_terms = {"", "generic", "unbranded", "no brand", "n/a", "na", "none"}
    prohibited_terms = {
        "ammunition",
        "firearm",
        "gun",
        "knife",
        "medical device",
        "medicine",
        "pesticide",
        "taser",
        "weapon",
    }
    warning_terms = {
        "baby",
        "bpa",
        "children",
        "cosmetic",
        "food contact",
        "kids",
        "pet medicine",
        "skin",
        "supplement",
        "toy",
    }

    def check(self, payload: RiskCheckRequest) -> ComplianceSkillResult:
        text = _flatten_payload_text(payload)
        lowered = text.lower()
        tags: list[str] = []
        reasons: list[str] = []
        compliance_result = ComplianceResult.PASS
        ip_risk_level = IPRiskLevel.LOW

        prohibited_matches = _matched_terms(lowered, self.prohibited_terms)
        if prohibited_matches:
            compliance_result = ComplianceResult.REJECT
            tags.append("明显合规风险")
            reasons.append(f"命中限制/高监管词：{', '.join(prohibited_matches)}")

        warning_matches = _matched_terms(lowered, self.warning_terms)
        if warning_matches and compliance_result != ComplianceResult.REJECT:
            compliance_result = ComplianceResult.WARNING
            tags.append("需合规人工确认")
            reasons.append(f"命中需人工确认词：{', '.join(warning_matches)}")

        brand_text = (payload.competitor_brand or "").strip()
        normalized_brand = brand_text.lower()
        protected_matches = _matched_terms(lowered, self.protected_brand_terms)
        if protected_matches:
            ip_risk_level = IPRiskLevel.HIGH
            tags.append("疑似知名品牌/IP词")
            reasons.append(f"标题、图片或草稿字段命中疑似IP词：{', '.join(protected_matches)}")
        elif normalized_brand not in self.generic_brand_terms and brand_text:
            ip_risk_level = IPRiskLevel.MEDIUM
            tags.append("疑似品牌词")
            reasons.append(f"竞品品牌字段存在非通用品牌：{brand_text}")

        if ip_risk_level in {IPRiskLevel.MEDIUM, IPRiskLevel.HIGH} and compliance_result == ComplianceResult.PASS:
            compliance_result = ComplianceResult.WARNING

        if not payload.competitor_title.strip() or not payload.competitor_main_image_url.strip():
            compliance_result = ComplianceResult.UNKNOWN
            ip_risk_level = IPRiskLevel.UNKNOWN
            tags.append("风险信息不足")
            reasons.append("缺少标题或主图，无法完成基础风险判断")

        risk_reason = "；".join(reasons) if reasons else "未发现明显合规/IP风险"
        output = ComplianceAdapterOutput(
            compliance_result=compliance_result.value,
            ip_risk_level=ip_risk_level.value,
            risk_tags=_dedupe(tags),
            risk_reason=risk_reason,
        )
        return ComplianceSkillResult(output=output, raw_output=output.model_dump())


class OpenAICompatibleComplianceSkillAdapter:
    adapter_name = "openai_compatible_compliance_xhigh_adapter"
    allowed_reasoning_efforts = {"low", "medium", "high", "xhigh"}
    allowed_thinking_types = {"enabled", "fast", "enabled_fast", "auto", "disabled"}
    allowed_api_surfaces = {"chat_completions", "responses"}
    allowed_web_search_modes = {"off", "presearch", "responses_tool"}
    allowed_web_search_tool_choices = {"auto", "required"}
    allowed_web_search_context_sizes = {"low", "medium", "high"}

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        system_prompt_text: str | None = None,
        timeout_seconds: int | None = None,
        api_surface: str | None = None,
        enable_web_search: bool | None = None,
        web_search_mode: str | None = None,
    ) -> None:
        self.base_url = (base_url or compliance_openai_base_url()).rstrip("/")
        self.api_key = api_key if api_key is not None else compliance_openai_api_key()
        self.model = model or compliance_openai_model()
        self.system_prompt_text = system_prompt_text or default_compliance_system_prompt()
        self.timeout_seconds = timeout_seconds or compliance_ai_timeout_seconds()
        self.reasoning_effort = _validated_reasoning_effort(compliance_reasoning_effort(), self.allowed_reasoning_efforts)
        self.thinking = _validated_thinking(compliance_thinking_type(), compliance_thinking_budget_tokens(), self.allowed_thinking_types)
        self.enable_web_search = compliance_enable_web_search() if enable_web_search is None else enable_web_search
        configured_web_search_mode = web_search_mode or compliance_web_search_mode()
        self.web_search_mode = _validated_web_search_mode(configured_web_search_mode, self.allowed_web_search_modes)
        if not self.enable_web_search:
            self.web_search_mode = "off"
        configured_surface = api_surface or compliance_openai_api_surface()
        self.api_surface = _validated_api_surface(configured_surface, self.allowed_api_surfaces)
        if self.enable_web_search and self.web_search_mode == "responses_tool":
            self.api_surface = "responses"
        self.web_search_tool_type = (compliance_web_search_tool_type() or "web_search").strip().lower()
        self.web_search_tool_choice = _validated_web_search_tool_choice(
            compliance_web_search_tool_choice(),
            self.allowed_web_search_tool_choices,
        )
        self.web_search_context_size = _validated_web_search_context_size(
            compliance_web_search_context_size(),
            self.allowed_web_search_context_sizes,
        )
        self.web_search_provider = compliance_web_search_provider()
        self.web_search_max_results = compliance_web_search_max_results()
        self.web_search_timeout_seconds = compliance_web_search_timeout_seconds()

    def check(self, payload: RiskCheckRequest) -> ComplianceSkillResult:
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY 或 COMPLIANCE_OPENAI_API_KEY 未配置")
        web_search_context = self._run_presearch(payload)
        request_payload = self._build_payload(payload, web_search_context=web_search_context)
        response_path = "/responses" if self.api_surface == "responses" else "/chat/completions"
        response = self._post_json(response_path, request_payload)
        content = _extract_response_content(response, self.api_surface)
        parsed = _parse_json_content(content)
        try:
            output = ComplianceAdapterOutput(**parsed)
        except ValidationError as exc:
            raise RuntimeError(f"AI合规输出JSON Schema不合格：{exc}") from exc
        return ComplianceSkillResult(
            output=output,
            raw_output={
                "model": self.model,
                "api_surface": self.api_surface,
                "web_search_enabled": self.enable_web_search,
                "web_search_mode": self.web_search_mode,
                "web_search_provider": self.web_search_provider if self.enable_web_search else None,
                "web_search_context": web_search_context.model_dump() if web_search_context else None,
                "web_search_tool_type": self.web_search_tool_type if self.enable_web_search else None,
                "reasoning_effort": request_payload.get("reasoning_effort"),
                "reasoning": request_payload.get("reasoning"),
                "thinking": request_payload.get("thinking"),
                "raw_content": content,
                "parsed": output.model_dump(),
            },
        )

    def _build_payload(self, payload: RiskCheckRequest, web_search_context: WebSearchContext | None = None) -> dict[str, Any]:
        if self.api_surface == "responses":
            return self._build_responses_payload(payload, web_search_context=web_search_context)
        return self._build_chat_completions_payload(payload, web_search_context=web_search_context)

    def _build_chat_completions_payload(self, payload: RiskCheckRequest, web_search_context: WebSearchContext | None = None) -> dict[str, Any]:
        chat_payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.system_prompt_text},
                {"role": "user", "content": _build_user_content(payload, web_search_context)},
            ],
            "temperature": 0.1,
            "max_tokens": 1200,
            "response_format": {"type": "json_object"},
        }
        if self.reasoning_effort:
            chat_payload["reasoning_effort"] = self.reasoning_effort
        if self.thinking:
            chat_payload["thinking"] = self.thinking
        return chat_payload

    def _build_responses_payload(self, payload: RiskCheckRequest, web_search_context: WebSearchContext | None = None) -> dict[str, Any]:
        responses_payload: dict[str, Any] = {
            "model": self.model,
            "input": [
                {"role": "system", "content": self.system_prompt_text},
                {"role": "user", "content": _build_user_content(payload, web_search_context)},
            ],
            "temperature": 0.1,
            "max_output_tokens": 1200,
            "text": {"format": {"type": "json_object"}},
        }
        if self.reasoning_effort:
            responses_payload["reasoning"] = {"effort": self.reasoning_effort}
        if self.thinking:
            responses_payload["thinking"] = self.thinking
        if self.enable_web_search:
            responses_payload["tools"] = [
                {
                    "type": self.web_search_tool_type,
                    "search_context_size": self.web_search_context_size,
                }
            ]
            if self.web_search_tool_choice:
                responses_payload["tool_choice"] = self.web_search_tool_choice
        return responses_payload

    def _run_presearch(self, payload: RiskCheckRequest) -> WebSearchContext | None:
        if not self.enable_web_search or self.web_search_mode != "presearch":
            return None
        query = build_compliance_search_query(payload)
        client = create_search_client(
            self.web_search_provider,
            timeout_seconds=self.web_search_timeout_seconds,
            max_results=self.web_search_max_results,
        )
        return client.search(query)

    def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"AI合规接口请求失败：HTTP {exc.code}，{body[:500]}") from exc
        except OSError as exc:
            raise RuntimeError(f"AI合规接口连接失败：{exc}") from exc
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"AI合规接口返回不是JSON：{body[:500]}") from exc


def _flatten_payload_text(payload: RiskCheckRequest) -> str:
    category = payload.competitor_category_tree
    if isinstance(category, (dict, list)):
        category_text = str(category)
    else:
        category_text = category or ""
    parts = [
        payload.competitor_title,
        payload.competitor_brand or "",
        payload.competitor_main_image_url,
        category_text,
        " ".join(payload.competitor_bullet_points),
        payload.sku_draft or "",
        payload.product_name_draft or "",
    ]
    return " ".join(parts)


def _matched_terms(text: str, terms: set[str]) -> list[str]:
    matches: list[str] = []
    for term in sorted(terms):
        pattern = r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])"
        if re.search(pattern, text):
            matches.append(term)
    return matches


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _parse_json_content(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise RuntimeError(f"AI合规输出不是合法JSON：{content[:500]}") from exc
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise RuntimeError("AI合规输出JSON根节点必须是对象")
    return data


def _build_user_content(payload: RiskCheckRequest, web_search_context: WebSearchContext | None = None) -> str:
    user_payload: dict[str, Any] = {"product_plan": payload.model_dump()}
    if web_search_context:
        user_payload["web_search_context"] = web_search_context.model_dump()
        user_payload["web_search_instruction"] = (
            "请结合 web_search_context 中的联网搜索结果判断品牌/IP、监管限制、平台合规和商品安全风险。"
            "搜索结果只作为证据上下文，不要照抄；最终仍只输出指定 JSON。"
        )
        user_payload["web_search_context_text"] = web_search_context.to_prompt_context()
    return json.dumps(user_payload, ensure_ascii=False)


def _extract_response_content(response: dict[str, Any], api_surface: str) -> str:
    if api_surface == "chat_completions":
        return str(response.get("choices", [{}])[0].get("message", {}).get("content", ""))

    output_text = response.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text

    text_parts: list[str] = []
    for output_item in response.get("output", []):
        if not isinstance(output_item, dict):
            continue
        for content_item in output_item.get("content", []):
            if not isinstance(content_item, dict):
                continue
            text = content_item.get("text")
            if isinstance(text, str):
                text_parts.append(text)
    if text_parts:
        return "\n".join(text_parts)

    raise RuntimeError(f"AI合规接口返回缺少可解析文本：{json.dumps(response, ensure_ascii=False)[:500]}")


def _validated_api_surface(value: str, allowed: set[str]) -> str:
    surface = (value or "").strip().lower().replace("-", "_")
    return surface if surface in allowed else "chat_completions"


def _validated_web_search_mode(value: str, allowed: set[str]) -> str:
    mode = (value or "").strip().lower().replace("-", "_")
    return mode if mode in allowed else "presearch"


def _validated_reasoning_effort(value: str, allowed: set[str]) -> str:
    effort = (value or "").strip().lower()
    return effort if effort in allowed else ""


def _validated_web_search_tool_choice(value: str, allowed: set[str]) -> str:
    choice = (value or "").strip().lower()
    return choice if choice in allowed else "required"


def _validated_web_search_context_size(value: str, allowed: set[str]) -> str:
    context_size = (value or "").strip().lower()
    return context_size if context_size in allowed else "low"


def _validated_thinking(thinking_type: str, budget_tokens: int, allowed: set[str]) -> dict[str, Any] | None:
    selected_type = (thinking_type or "").strip().lower()
    if selected_type and selected_type not in allowed:
        return None
    thinking: dict[str, Any] = {}
    if selected_type:
        thinking["type"] = selected_type
    if budget_tokens > 0:
        thinking["budget_tokens"] = budget_tokens
    return thinking or None
