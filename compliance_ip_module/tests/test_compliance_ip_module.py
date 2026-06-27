from __future__ import annotations

from pathlib import Path
from typing import Any
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from compliance_app.main import create_app


@pytest.fixture()
def database_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'compliance_ip_test.sqlite3'}"


@pytest.fixture()
def client(database_url: str) -> TestClient:
    app = create_app(database_url)
    with TestClient(app) as test_client:
        yield test_client


def test_health(client: TestClient) -> None:
    data = _data(client.get("/api/v1/health"))

    assert data["service"] == "compliance-ip-module"


def test_debug_frontend_loads(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "合规/IP筛选工作台" in response.text
    assert "/static/app.js" in response.text


def test_static_assets_load(client: TestClient) -> None:
    response = client.get("/static/app.js")

    assert response.status_code == 200
    assert "runRiskCheck" in response.text
    assert "batchRiskCheck" in response.text


def test_frontend_has_batch_controls(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "批量 AI 筛选" in response.text
    assert "商品详情" in response.text
    assert "batchRiskCheckBtn" in response.text
    assert "batchSelect" in response.text
    assert "workbench-6" in response.text
    assert "loadBatchBtn" not in response.text
    assert "promptConfigInput" not in response.text


def test_frontend_bootstraps_latest_batch(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from compliance_app import main

    class FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def list_batches(self, **kwargs: Any) -> dict[str, Any]:
            return {"items": [{"batch_id": "BAT_LATEST", "site_code": "US", "batch_status": "collected", "store_name": "Latest Store"}]}

    monkeypatch.setattr(main, "AIPlanModuleClient", FakeClient)

    response = client.get("/")

    assert response.status_code == 200
    assert '<option value="BAT_LATEST" selected>' in response.text
    assert "BAT_LATEST / US / collected / Latest Store" in response.text
    assert '"batch_id": "BAT_LATEST"' in response.text


def test_settings_page_has_prompt_controls(client: TestClient) -> None:
    response = client.get("/settings")

    assert response.status_code == 200
    assert "AI 提示词" in response.text
    assert "promptConfigInput" in response.text
    assert "/static/settings.js" in response.text


def test_low_risk_passes_and_listing_gate_allows(client: TestClient) -> None:
    result = _risk_check(client, "PLAN_LOW_001", title="Stainless Steel Sink Drain Filter 2 Pack", brand="Generic")

    assert result["compliance_result"] == "pass"
    assert result["ip_risk_level"] == "low"
    assert result["risk_review_required"] is False
    assert result["risk_review_status"] == "not_required"
    assert result["plan_status_after"] == "risk_passed"

    gate = _data(client.post("/api/v1/product-plans/PLAN_LOW_001/listing-gate", json={"operator": "tester"}))
    assert gate["listing_allowed"] is True


def test_brand_word_requires_pending_review(client: TestClient) -> None:
    result = _risk_check(client, "PLAN_BRAND_001", title="Disney Mickey Storage Box for Kids Room", brand="Disney")

    assert result["compliance_result"] == "warning"
    assert result["ip_risk_level"] == "high"
    assert result["risk_review_required"] is True
    assert result["risk_review_status"] == "pending"
    assert "疑似知名品牌/IP词" in result["risk_tags"]

    state = _data(client.get("/api/v1/product-plans/PLAN_BRAND_001/risk-state"))
    assert state["listing_allowed"] is False
    assert state["plan_status"] == "risk_rejected"


def test_risk_states_api_lists_latest_state(client: TestClient) -> None:
    _risk_check(client, "PLAN_STATE_001", title="Disney Mickey Storage Box for Kids Room", brand="Disney")

    states = _data(client.get("/api/v1/risk-states?page=1&page_size=10"))

    assert states["total"] == 1
    assert states["items"][0]["plan_id"] == "PLAN_STATE_001"
    assert states["items"][0]["risk_review_status"] == "pending"


def test_batch_risk_candidates_merge_ai_plan_data_and_risk_state(database_url: str) -> None:
    from compliance_app.core.database import get_connection, init_db
    from compliance_app.core.schemas import BatchRiskCandidateQuery
    from compliance_app.services.batch import list_risk_candidates

    init_db(database_url)
    with get_connection(database_url) as conn:
        _risk_check_direct(conn, "PLAN_BATCH_002", title="Disney Mickey Storage Box", brand="Disney")
        data = list_risk_candidates(
            conn,
            "BAT_TEST_001",
            BatchRiskCandidateQuery(max_plans=10),
            upstream_client=FakeAIPlanClient(),
        )
        conn.commit()

    assert data["total"] == 2
    buckets = {item["plan_id"]: item["risk_bucket"] for item in data["items"]}
    assert buckets["PLAN_BATCH_001"] == "pending"
    assert buckets["PLAN_BATCH_002"] == "review_pending"
    first = data["items"][0]
    assert first["competitor_title"] == "Stainless Steel Sink Drain Filter"
    assert first["sku_draft"] == "AX-Sink-Filter-2pcs"


def test_batch_risk_check_screens_pending_manual_approved_plans(database_url: str) -> None:
    from compliance_app.core.database import get_connection, init_db
    from compliance_app.core.schemas import BatchRiskCheckRequest
    from compliance_app.services.batch import run_batch_risk_check

    init_db(database_url)
    with get_connection(database_url) as conn:
        data = run_batch_risk_check(
            conn,
            "BAT_TEST_001",
            BatchRiskCheckRequest(max_plans=10, concurrency=2, adapter_mode="rule_mock", operator="tester"),
            database_url=database_url,
            upstream_client=FakeAIPlanClient(),
        )
        conn.commit()

    assert data["batch_check"]["requested"] == 2
    assert data["batch_check"]["succeeded"] == 2
    assert data["batch_check"]["failed"] == 0
    buckets = {item["plan_id"]: item["risk_bucket"] for item in data["items"]}
    assert buckets["PLAN_BATCH_001"] == "passed"
    assert buckets["PLAN_BATCH_002"] == "review_pending"


def test_prompt_config_can_be_saved_and_loaded(client: TestClient) -> None:
    prompt = "你是合规/IP预筛助手，只返回合法 JSON，并严格输出风险字段。"

    saved = _data(
        client.put(
            "/api/v1/prompt-configs/compliance-risk-check",
            json={"system_prompt": prompt, "operator": "tester"},
        )
    )
    loaded = _data(client.get("/api/v1/prompt-configs/compliance-risk-check"))

    assert saved["system_prompt"] == prompt
    assert saved["updated_by"] == "tester"
    assert loaded["system_prompt"] == prompt


def test_risk_history_can_filter_by_plan_ids(client: TestClient) -> None:
    _risk_check(client, "PLAN_FILTER_001", title="Generic Sink Filter", brand="Generic")
    _risk_check(client, "PLAN_FILTER_002", title="Disney Mickey Storage Box", brand="Disney")

    states = _data(client.get("/api/v1/risk-states?plan_ids=PLAN_FILTER_002"))
    checks = _data(client.get("/api/v1/risk-checks?plan_ids=PLAN_FILTER_002"))
    exceptions = _data(client.get("/api/v1/exceptions?plan_ids=PLAN_FILTER_002"))

    assert states["total"] == 1
    assert states["items"][0]["plan_id"] == "PLAN_FILTER_002"
    assert checks["total"] == 1
    assert checks["items"][0]["plan_id"] == "PLAN_FILTER_002"
    assert exceptions["total"] >= 1
    assert {item["related_object_id"] for item in exceptions["items"]} == {"PLAN_FILTER_002"}


def test_upstream_batches_endpoint_proxies_ai_module(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from compliance_app.api import routes

    class FakeClient:
        base_url = "http://ai-plan.test"

        def list_batches(self, **kwargs: Any) -> dict[str, Any]:
            assert kwargs["has_candidates"] is True
            return {"items": [{"batch_id": "BAT_TEST_001", "site_code": "US"}], "total": 1}

    monkeypatch.setattr(routes, "AIPlanModuleClient", FakeClient)

    data = _data(client.get("/api/v1/upstream/batches"))

    assert data["upstream_base_url"] == "http://ai-plan.test"
    assert data["items"][0]["batch_id"] == "BAT_TEST_001"


def test_concurrent_risk_checks_are_supported(client: TestClient) -> None:
    plan_ids = [f"PLAN_CONCURRENT_{index:03d}" for index in range(6)]

    with ThreadPoolExecutor(max_workers=3) as executor:
        results = list(
            executor.map(
                lambda plan_id: _risk_check(client, plan_id, title=f"Generic Sink Filter {plan_id}", brand="Generic"),
                plan_ids,
            )
        )

    assert len(results) == 6
    assert {item["compliance_result"] for item in results} == {"pass"}


def test_high_risk_blocks_listing_before_review(client: TestClient) -> None:
    _risk_check(client, "PLAN_HIGH_001", title="Pokemon Pikachu Party Favor Toy Set", brand="Pokemon")

    response = client.post("/api/v1/product-plans/PLAN_HIGH_001/listing-gate", json={"operator": "tester"})

    assert response.status_code == 409
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "AUTO_LISTING_BLOCKED"
    assert "IP风险等级为 high，需要人工风险放行" in body["error"]["details"]["block_reasons"]


def test_manual_approval_unblocks_without_overwriting_original_risk(client: TestClient) -> None:
    _risk_check(client, "PLAN_APPROVE_001", title="Lego Compatible Building Brick Display Stand", brand="LEGO")

    reviewed = _data(
        client.post(
            "/api/v1/product-plans/PLAN_APPROVE_001/risk-review",
            json={"decision": "approved", "reviewer": "阿星", "reason": "人工确认不使用品牌词和侵权图案，仅测试通用支架"},
        )
    )

    assert reviewed["risk_review_status"] == "approved"
    assert reviewed["compliance_result"] == "warning"
    assert reviewed["ip_risk_level"] == "high"
    assert reviewed["plan_status"] == "risk_approved"
    assert reviewed["listing_allowed"] is True

    gate = _data(client.post("/api/v1/product-plans/PLAN_APPROVE_001/listing-gate", json={"operator": "tester"}))
    assert gate["listing_allowed"] is True


def test_manual_rejection_keeps_listing_blocked(client: TestClient) -> None:
    _risk_check(client, "PLAN_REJECT_001", title="Disney Mickey Silicone Cake Mold", brand="Disney")

    reviewed = _data(
        client.post(
            "/api/v1/product-plans/PLAN_REJECT_001/risk-review",
            json={"decision": "rejected", "reviewer": "阿星", "reason": "品牌/IP风险明显，不进入测试"},
        )
    )

    assert reviewed["risk_review_status"] == "rejected"
    assert reviewed["plan_status"] == "manual_rejected"
    assert reviewed["listing_allowed"] is False

    response = client.post("/api/v1/product-plans/PLAN_REJECT_001/listing-gate", json={"operator": "tester"})
    assert response.status_code == 409


def test_restricted_product_is_compliance_reject(client: TestClient) -> None:
    result = _risk_check(client, "PLAN_RESTRICT_001", title="Outdoor Camping Knife with Sheath", brand="Generic")

    assert result["compliance_result"] == "reject"
    assert result["risk_review_required"] is True
    assert result["plan_status_after"] == "risk_rejected"

    exceptions = _data(client.get("/api/v1/exceptions"))
    assert exceptions["total"] >= 1
    assert exceptions["items"][0]["exception_pool"] == "合规风险池"


def test_openai_compliance_adapter_builds_xhigh_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    from compliance_app.core.schemas import RiskCheckRequest
    from compliance_app.services.adapter import OpenAICompatibleComplianceSkillAdapter

    monkeypatch.setenv("COMPLIANCE_REASONING_EFFORT", "xhigh")
    adapter = OpenAICompatibleComplianceSkillAdapter(
        api_key="test-key",
        base_url="http://ai.test/v1",
        model="gpt-5.5",
        api_surface="chat_completions",
        enable_web_search=False,
    )
    payload = adapter._build_payload(
        RiskCheckRequest(
            plan_id="PLAN_XHIGH_001",
            candidate_id="CAN_XHIGH_001",
            competitor_title="Disney Mickey Storage Box for Kids Room",
            competitor_brand="Disney",
            competitor_category_tree="Home > Storage",
            competitor_bullet_points=["Kids room organizer"],
            competitor_main_image_url="https://example.com/product.jpg",
            sku_draft="AX-Storage-Box-1pc",
            product_name_draft="阿星-收纳盒-1pc",
            adapter_mode="openai",
            operator="tester",
        )
    )

    assert payload["model"] == "gpt-5.5"
    assert payload["reasoning_effort"] == "xhigh"
    assert payload["response_format"] == {"type": "json_object"}


def test_openai_compliance_adapter_builds_web_search_responses_xhigh_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    from compliance_app.core.schemas import RiskCheckRequest
    from compliance_app.services.adapter import OpenAICompatibleComplianceSkillAdapter

    monkeypatch.setenv("COMPLIANCE_REASONING_EFFORT", "xhigh")
    monkeypatch.setenv("COMPLIANCE_WEB_SEARCH_CONTEXT_SIZE", "medium")
    adapter = OpenAICompatibleComplianceSkillAdapter(
        api_key="test-key",
        base_url="http://ai.test/v1",
        model="gpt-5.5",
        api_surface="responses",
        enable_web_search=True,
    )
    payload = adapter._build_payload(
        RiskCheckRequest(
            plan_id="PLAN_SEARCH_001",
            candidate_id="CAN_SEARCH_001",
            competitor_title="Disney Mickey Storage Box for Kids Room",
            competitor_brand="Disney",
            competitor_category_tree="Home > Storage",
            competitor_bullet_points=["Kids room organizer"],
            competitor_main_image_url="https://example.com/product.jpg",
            sku_draft="AX-Storage-Box-1pc",
            product_name_draft="阿星-收纳盒-1pc",
            adapter_mode="openai",
            operator="tester",
        )
    )

    assert payload["model"] == "gpt-5.5"
    assert payload["reasoning"] == {"effort": "xhigh"}
    assert payload["tools"] == [{"type": "web_search", "search_context_size": "medium"}]
    assert payload["tool_choice"] == "required"
    assert payload["text"] == {"format": {"type": "json_object"}}


def test_openai_compliance_adapter_builds_presearch_chat_xhigh_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    from compliance_app.core.schemas import RiskCheckRequest
    from compliance_app.services.adapter import OpenAICompatibleComplianceSkillAdapter
    from compliance_app.services.web_search import WebSearchContext, WebSearchItem

    monkeypatch.setenv("COMPLIANCE_REASONING_EFFORT", "xhigh")
    adapter = OpenAICompatibleComplianceSkillAdapter(
        api_key="test-key",
        base_url="http://ai.test/v1",
        model="gpt-5.5",
        api_surface="chat_completions",
        enable_web_search=True,
        web_search_mode="presearch",
    )
    search_context = WebSearchContext(
        query="Disney Mickey storage box trademark compliance",
        provider="test_search",
        items=[WebSearchItem(title="Mickey Mouse trademark", url="https://example.com/ip", snippet="Disney owns Mickey Mouse marks.")],
    )
    payload = adapter._build_payload(
        RiskCheckRequest(
            plan_id="PLAN_PRESEARCH_001",
            candidate_id="CAN_PRESEARCH_001",
            competitor_title="Disney Mickey Storage Box for Kids Room",
            competitor_brand="Disney",
            competitor_category_tree="Home > Storage",
            competitor_bullet_points=["Kids room organizer"],
            competitor_main_image_url="https://example.com/product.jpg",
            sku_draft="AX-Storage-Box-1pc",
            product_name_draft="阿星-收纳盒-1pc",
            adapter_mode="openai",
            operator="tester",
        ),
        web_search_context=search_context,
    )
    user_content = payload["messages"][1]["content"]

    assert payload["reasoning_effort"] == "xhigh"
    assert payload["response_format"] == {"type": "json_object"}
    assert "web_search_context" in user_content
    assert "Mickey Mouse trademark" in user_content


def test_jina_bing_search_parser_and_query_builder() -> None:
    from compliance_app.core.schemas import RiskCheckRequest
    from compliance_app.services.web_search import _parse_jina_bing_results, build_compliance_search_query

    markdown = """
1.   ## [**The Walt Disney Company** - Wikipedia](https://www.bing.com/ck/a?!&&u=a1aHR0cHM6Ly9lbi53aWtpcGVkaWEub3JnL3dpa2kvVGhlX1dhbHRfRGlzbmV5X0NvbXBhbnk&ntb=1)

The Walt Disney Company is an American multinational mass media and entertainment conglomerate.

2.   ## [Login to Disney+ | Login or Signup](https://www.bing.com/ck/a?!&&u=a1aHR0cHM6Ly93d3cuZGlzbmV5cGx1cy5jb20vaWRlbnRpdHkvbG9naW4&ntb=1)

Log in to Disney+ with your account.
"""
    items = _parse_jina_bing_results(markdown, 5)
    query = build_compliance_search_query(
        RiskCheckRequest(
            plan_id="PLAN_QUERY_001",
            candidate_id="CAN_QUERY_001",
            competitor_title="Generic stainless steel sink drain filter",
            competitor_brand="Generic",
            competitor_category_tree="Home > Kitchen",
            competitor_bullet_points=[],
            competitor_main_image_url="https://example.com/product.jpg",
            adapter_mode="openai",
            operator="tester",
        )
    )

    assert len(items) == 1
    assert items[0].title == "The Walt Disney Company Wikipedia"
    assert items[0].url == "https://en.wikipedia.org/wiki/The_Walt_Disney_Company"
    assert "Generic" not in query
    assert "stainless steel sink drain filter" in query


def _risk_check(client: TestClient, plan_id: str, *, title: str, brand: str | None = None) -> dict[str, Any]:
    return _data(
        client.post(
            f"/api/v1/product-plans/{plan_id}/risk-check",
            json={
                "plan_id": plan_id,
                "candidate_id": plan_id.replace("PLAN", "CAN"),
                "competitor_title": title,
                "competitor_brand": brand,
                "competitor_category_tree": "Home > Kitchen",
                "competitor_bullet_points": ["Durable everyday household accessory"],
                "competitor_main_image_url": "https://example.com/product.jpg",
                "sku_draft": "AX-Generic-Product-1pc",
                "product_name_draft": "阿星-通用商品-1pc",
                "adapter_mode": "rule_mock",
                "operator": "tester",
            },
        )
    )


def _risk_check_direct(conn, plan_id: str, *, title: str, brand: str | None = None) -> dict[str, Any]:
    from compliance_app.core.schemas import RiskCheckRequest
    from compliance_app.services.risk import run_risk_check

    return run_risk_check(
        conn,
        plan_id,
        RiskCheckRequest(
            plan_id=plan_id,
            candidate_id=plan_id.replace("PLAN", "CAN"),
            competitor_title=title,
            competitor_brand=brand,
            competitor_category_tree="Home > Kitchen",
            competitor_bullet_points=["Durable everyday household accessory"],
            competitor_main_image_url="https://example.com/product.jpg",
            sku_draft="AX-Generic-Product-1pc",
            product_name_draft="阿星-通用商品-1pc",
            adapter_mode="rule_mock",
            operator="tester",
        ),
    )


class FakeAIPlanClient:
    base_url = "http://ai-plan.test"

    def list_product_plans(self, *, batch_id: str, plan_status: str, page: int, page_size: int, sort_by: str, sort_order: str) -> dict[str, Any]:
        assert batch_id == "BAT_TEST_001"
        assert plan_status == "manual_approved"
        if page > 1:
            return {"items": [], "page": page, "page_size": page_size, "total": 2}
        return {
            "items": [
                _fake_plan("PLAN_BATCH_001", "CAN_BATCH_001", "Stainless Steel Sink Drain Filter", "Generic", "AX-Sink-Filter-2pcs"),
                _fake_plan("PLAN_BATCH_002", "CAN_BATCH_002", "Disney Mickey Storage Box", "Disney", "AX-Storage-Box-1pc"),
            ],
            "page": page,
            "page_size": page_size,
            "total": 2,
        }


def _fake_plan(plan_id: str, candidate_id: str, title: str, brand: str, sku: str) -> dict[str, Any]:
    return {
        "plan_id": plan_id,
        "candidate_id": candidate_id,
        "batch_id": "BAT_TEST_001",
        "plan_status": "manual_approved",
        "our_pcs_count": "1pc",
        "our_listing_price": 9.99,
        "our_listing_currency": "USD",
        "sku_draft": sku,
        "product_name_draft": "阿星-测试商品-1pc",
        "candidate_snapshot": {
            "competitor_asin": candidate_id.replace("CAN", "B0"),
            "competitor_title": title,
            "competitor_brand": brand,
            "competitor_category_tree": "Home > Kitchen",
            "competitor_bullet_points": ["Durable household item"],
            "competitor_main_image_url": "https://example.com/product.jpg",
        },
    }


def _data(response) -> Any:
    assert response.status_code < 400, response.text
    body = response.json()
    assert body["success"] is True, body
    return body["data"]
