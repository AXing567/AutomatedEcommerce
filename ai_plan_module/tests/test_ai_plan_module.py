from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ai_plan_app.core.schemas import AIPlanOutput, PlanOutput, UpstreamBatch, UpstreamCandidate
from ai_plan_app.core.errors import AppError
from ai_plan_app.main import create_app
from ai_plan_app.services.adapter import AIPlanResult, OpenAICompatibleAIPlanAdapter, RuleMockAIPlanAdapter
from ai_plan_app.services.plans import generate_plans_for_candidate
from ai_plan_app.services.prompts import repair_prompt_mojibake


@pytest.fixture()
def database_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'ai_plan_test.sqlite3'}"


@pytest.fixture()
def client(database_url: str) -> TestClient:
    app = create_app(database_url)
    with TestClient(app) as test_client:
        yield test_client


class FakeUpstreamClient:
    base_url = "http://seller-module.test"

    def __init__(self, candidate: UpstreamCandidate | None = None, batch: UpstreamBatch | None = None) -> None:
        self.candidate = candidate or sample_candidate()
        self.batch = batch or sample_batch()

    def get_candidate(self, candidate_id: str) -> UpstreamCandidate:
        assert candidate_id == self.candidate.candidate_id
        return self.candidate

    def get_batch(self, batch_id: str) -> UpstreamBatch:
        assert batch_id == self.batch.batch_id
        return self.batch

    def list_candidates(
        self,
        *,
        batch_id: str,
        page: int = 1,
        page_size: int = 50,
        candidate_status: str = "collected",
        sort_by: str = "id",
        sort_order: str = "asc",
    ) -> dict[str, Any]:
        return {"items": [self.candidate.model_dump()], "page": page, "page_size": page_size, "total": 1}


class BadSkuAdapter(RuleMockAIPlanAdapter):
    def generate_plans(self, *, candidate: UpstreamCandidate, batch: UpstreamBatch, prompt_version: str = "test") -> AIPlanResult:
        output = AIPlanOutput(
            plans=[
                PlanOutput(
                    our_pcs_count="1pc",
                    our_listing_price=9.99,
                    our_listing_currency="USD",
                    sku_draft="AX-Invalid SKU-1pc",
                    product_name_draft="阿星-非法SKU-1pc",
                    estimated_purchase_price_tag="excellent",
                    estimated_weight_tag="excellent",
                    estimated_volume_tag="excellent",
                )
            ]
        )
        return AIPlanResult(output=output, raw_output={"plans": [plan.model_dump() for plan in output.plans]})


class WrongOwnerAdapter(RuleMockAIPlanAdapter):
    def generate_plans(self, *, candidate: UpstreamCandidate, batch: UpstreamBatch, prompt_version: str = "test") -> AIPlanResult:
        output = AIPlanOutput(
            plans=[
                PlanOutput(
                    our_pcs_count="1pc",
                    our_listing_price=9.99,
                    our_listing_currency="USD",
                    sku_draft="ZZ-Fake-Product-1pc",
                    product_name_draft="别人-假商品-1pc",
                    estimated_purchase_price_tag="excellent",
                    estimated_weight_tag="excellent",
                    estimated_volume_tag="excellent",
                )
            ]
        )
        return AIPlanResult(output=output, raw_output={"plans": [plan.model_dump() for plan in output.plans]})


class WrongRetryPcsAdapter(RuleMockAIPlanAdapter):
    def generate_plans(
        self,
        *,
        candidate: UpstreamCandidate,
        batch: UpstreamBatch,
        prompt_version: str = "test",
        retry_source_plan: dict[str, Any] | None = None,
    ) -> AIPlanResult:
        output = AIPlanOutput(
            plans=[
                PlanOutput(
                    our_pcs_count="2pcs",
                    our_listing_price=8.99,
                    our_listing_currency="USD",
                    sku_draft="AX-Retry-Wrong-2pcs",
                    product_name_draft="闃挎槦-閲嶈瘯閿欒-1pc",
                    estimated_purchase_price_tag="excellent",
                    estimated_weight_tag="excellent",
                    estimated_volume_tag="excellent",
                )
            ]
        )
        return AIPlanResult(output=output, raw_output={"plans": [plan.model_dump() for plan in output.plans], "retry_source_plan": retry_source_plan})


class SingularPcsChineseNameAdapter(RuleMockAIPlanAdapter):
    def generate_plans(self, *, candidate: UpstreamCandidate, batch: UpstreamBatch, prompt_version: str = "test") -> AIPlanResult:
        output = AIPlanOutput(
            plans=[
                PlanOutput(
                    our_pcs_count="2pcs",
                    our_listing_price=14.99,
                    our_listing_currency="USD",
                    sku_draft="AX-Vline-Mask-Lilac-2pc",
                    product_name_draft="阿星-V脸提拉面罩-丁香紫S码-2pc",
                    estimated_purchase_price_tag="excellent",
                    estimated_weight_tag="excellent",
                    estimated_volume_tag="good",
                )
            ]
        )
        return AIPlanResult(output=output, raw_output={"plans": [plan.model_dump() for plan in output.plans]})


class MultiplePlansAdapter(RuleMockAIPlanAdapter):
    def generate_plans(self, *, candidate: UpstreamCandidate, batch: UpstreamBatch, prompt_version: str = "test") -> AIPlanResult:
        output = AIPlanOutput(
            plans=[
                PlanOutput(
                    our_pcs_count="1pc",
                    our_listing_price=9.99,
                    our_listing_currency="USD",
                    sku_draft="AX-Garden-Flag-1pc",
                    product_name_draft="阿星-花园旗-1pc",
                    estimated_purchase_price_tag="excellent",
                    estimated_weight_tag="excellent",
                    estimated_volume_tag="good",
                ),
                PlanOutput(
                    our_pcs_count="2pcs",
                    our_listing_price=14.99,
                    our_listing_currency="USD",
                    sku_draft="AX-Garden-Flag-2pcs",
                    product_name_draft="阿星-花园旗-2pcs",
                    estimated_purchase_price_tag="excellent",
                    estimated_weight_tag="excellent",
                    estimated_volume_tag="good",
                ),
            ]
        )
        return AIPlanResult(output=output, raw_output={"plans": [plan.model_dump() for plan in output.plans]})


class CapturingOpenAIAdapter(OpenAICompatibleAIPlanAdapter):
    def __init__(self) -> None:
        super().__init__(base_url="http://ai.test/v1", api_key="test-key", model="test-model")
        self.captured_payload: dict[str, Any] | None = None

    def _post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.captured_payload = payload
        return {"choices": [{"message": {"content": '{"plans":[],"reject_reason":null}'}}]}


def test_health(client: TestClient) -> None:
    data = _data(client.get("/api/v1/health"))

    assert data["service"] == "ai-plan-module"


def test_generate_plans_from_real_candidate_shape(database_url: str) -> None:
    from ai_plan_app.core.database import get_connection, init_db
    from ai_plan_app.core.schemas import GeneratePlansRequest

    init_db(database_url)
    with get_connection(database_url) as conn:
        result = generate_plans_for_candidate(
            conn,
            "CAN_TEST_001",
            GeneratePlansRequest(operator="tester", adapter_mode="rule_mock"),
            upstream_client=FakeUpstreamClient(),
        )
        conn.commit()

    assert result["candidate_id"] == "CAN_TEST_001"
    assert len(result["plans"]) == 1
    assert result["plans"][0]["plan_id"].startswith("PLAN_")
    assert result["plans"][0]["candidate_snapshot"]["competitor_asin"] == "B0REALTEST"
    assert result["plans"][0]["competitor_asin"] == "B0REALTEST"
    assert result["plans"][0]["plan_status"] in {"ai_passed", "ai_rejected"}
    assert result["plans"][0]["competitor_original_price"] == 12.99
    assert result["plans"][0]["competitor_original_currency"] == "USD"
    assert result["plans"][0]["competitor_original_pcs_count"] == "2pcs"
    assert result["plans"][0]["competitor_pcs_count"] == "2pcs"
    assert result["plans"][0]["source_asin_price"] == 12.99
    assert result["plans"][0]["source_asin_currency"] == "USD"
    assert result["plans"][0]["source_asin_pcs_count"] == "2pcs"
    assert "ai_recommend_reason" in result["plans"][0]
    assert "ai_risk_note" in result["plans"][0]


def test_bad_sku_creates_ai_output_exception(database_url: str) -> None:
    from ai_plan_app.core.database import get_connection, init_db
    from ai_plan_app.core.schemas import GeneratePlansRequest
    from ai_plan_app.services.repository import paginated_rows

    init_db(database_url)
    with get_connection(database_url) as conn:
        result = generate_plans_for_candidate(
            conn,
            "CAN_TEST_001",
            GeneratePlansRequest(operator="tester", adapter_mode="rule_mock"),
            upstream_client=FakeUpstreamClient(),
            adapter=BadSkuAdapter(),
        )
        exceptions = paginated_rows(conn, "exception_cases")["items"]
        conn.commit()

    assert result["plans"] == []
    assert result["validation_errors"]
    assert exceptions[0]["exception_type"] == "AI_OUTPUT_SCHEMA_INVALID"


def test_owner_identity_is_enforced_after_ai_output(database_url: str) -> None:
    from ai_plan_app.core.database import get_connection, init_db
    from ai_plan_app.core.schemas import GeneratePlansRequest

    init_db(database_url)
    with get_connection(database_url) as conn:
        result = generate_plans_for_candidate(
            conn,
            "CAN_TEST_001",
            GeneratePlansRequest(operator="tester", adapter_mode="rule_mock"),
            upstream_client=FakeUpstreamClient(),
            adapter=WrongOwnerAdapter(),
        )
        conn.commit()

    plan = result["plans"][0]
    assert plan["sku_draft"].startswith("AX-")
    assert plan["sku_draft"].endswith("-1pc")
    assert plan["product_name_draft"].startswith("阿星-")
    assert plan["product_name_draft"].endswith("-1pc")
    assert plan["competitor_asin"] == "B0REALTEST"


def test_product_name_keeps_chinese_core_when_normalizing_pcs_suffix(database_url: str) -> None:
    from ai_plan_app.core.database import get_connection, init_db
    from ai_plan_app.core.schemas import GeneratePlansRequest

    init_db(database_url)
    with get_connection(database_url) as conn:
        result = generate_plans_for_candidate(
            conn,
            "CAN_TEST_001",
            GeneratePlansRequest(operator="tester", adapter_mode="rule_mock"),
            upstream_client=FakeUpstreamClient(candidate=sample_candidate(competitor_pcs_count="1pc")),
            adapter=SingularPcsChineseNameAdapter(),
        )
        conn.commit()

    plan = result["plans"][0]
    assert plan["product_name_draft"] == "阿星-V脸提拉面罩-丁香紫S码-2pcs"
    assert "Graphene" not in plan["product_name_draft"]


def test_generate_candidate_persists_only_one_plan_when_ai_returns_multiple(database_url: str) -> None:
    from ai_plan_app.core.database import get_connection, init_db
    from ai_plan_app.core.schemas import GeneratePlansRequest

    init_db(database_url)
    with get_connection(database_url) as conn:
        result = generate_plans_for_candidate(
            conn,
            "CAN_TEST_001",
            GeneratePlansRequest(operator="tester", adapter_mode="rule_mock"),
            upstream_client=FakeUpstreamClient(),
            adapter=MultiplePlansAdapter(),
        )
        saved_count = conn.execute("SELECT COUNT(*) AS total FROM product_plans").fetchone()["total"]
        conn.commit()

    assert len(result["plans"]) == 1
    assert result["plans"][0]["our_pcs_count"] == "1pc"
    assert saved_count == 1


def test_retry_plan_keeps_source_plan_pcs(database_url: str) -> None:
    from ai_plan_app.core.database import get_connection, init_db
    from ai_plan_app.core.schemas import GeneratePlansRequest, RetryPlanRequest
    from ai_plan_app.services.plans import retry_product_plan

    init_db(database_url)
    upstream_client = FakeUpstreamClient(candidate=sample_candidate(competitor_pcs_count="2pcs"))
    with get_connection(database_url) as conn:
        initial = generate_plans_for_candidate(
            conn,
            "CAN_TEST_001",
            GeneratePlansRequest(operator="tester", adapter_mode="rule_mock"),
            upstream_client=upstream_client,
        )
        source_plan = initial["plans"][0]
        retried = retry_product_plan(conn, source_plan["plan_id"], RetryPlanRequest(operator="tester", adapter_mode="rule_mock"), upstream_client=upstream_client)
        conn.commit()

    assert retried["retried_plan_id"] == source_plan["plan_id"]
    assert len(retried["plans"]) == 1
    assert retried["plans"][0]["our_pcs_count"] == source_plan["our_pcs_count"]


def test_retry_plan_rejects_ai_output_with_different_pcs(database_url: str) -> None:
    from ai_plan_app.core.database import get_connection, init_db
    from ai_plan_app.core.schemas import GeneratePlansRequest, RetryPlanRequest
    from ai_plan_app.services.plans import retry_product_plan

    init_db(database_url)
    upstream_client = FakeUpstreamClient(candidate=sample_candidate(competitor_pcs_count="2pcs"))
    with get_connection(database_url) as conn:
        initial = generate_plans_for_candidate(
            conn,
            "CAN_TEST_001",
            GeneratePlansRequest(operator="tester", adapter_mode="rule_mock"),
            upstream_client=upstream_client,
        )
        source_plan = initial["plans"][0]
        with pytest.raises(AppError) as exc_info:
            retry_product_plan(
                conn,
                source_plan["plan_id"],
                RetryPlanRequest(operator="tester", adapter_mode="rule_mock"),
                upstream_client=upstream_client,
                adapter=WrongRetryPcsAdapter(),
            )
        plan_count = conn.execute("SELECT COUNT(*) AS total FROM product_plans").fetchone()["total"]
        conn.commit()

    assert exc_info.value.message == "重试未生成与原方案一致的有效结果"
    assert "重试结果数量不一致" in exc_info.value.details["validation_errors"][0]
    assert plan_count == 1


def test_openai_adapter_uses_json_mode_by_default() -> None:
    adapter = CapturingOpenAIAdapter()

    adapter.generate_plans(candidate=sample_candidate(), batch=sample_batch())

    assert adapter.captured_payload is not None
    assert adapter.captured_payload["response_format"] == {"type": "json_object"}
    user_content = adapter.captured_payload["messages"][1]["content"]
    assert '"max_plans": 1' in user_content


def test_ai_output_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        AIPlanOutput(
            plans=[
                {
                    "our_pcs_count": "1pc",
                    "our_listing_price": 9.99,
                    "our_listing_currency": "USD",
                    "sku_draft": "AX-Garden-Flag-1pc",
                    "product_name_draft": "阿星-花园旗-1pc",
                    "estimated_purchase_price_tag": "excellent",
                    "estimated_weight_tag": "excellent",
                    "estimated_volume_tag": "good",
                    "unexpected_score": 98,
                }
            ],
            reject_reason=None,
        )


def test_frontend_plan_list_shows_asin(database_url: str) -> None:
    from ai_plan_app.core.database import get_connection, init_db
    from ai_plan_app.core.schemas import GeneratePlansRequest

    init_db(database_url)
    with get_connection(database_url) as conn:
        generate_plans_for_candidate(
            conn,
            "CAN_TEST_001",
            GeneratePlansRequest(operator="tester", adapter_mode="rule_mock"),
            upstream_client=FakeUpstreamClient(),
        )
        conn.commit()

    client = TestClient(create_app(database_url))
    response = client.get("/?batch_id=BAT_TEST_US_001")

    assert response.status_code == 200
    assert "ASIN B0REALTEST" in response.text


def test_api_returns_json_for_unhandled_errors(database_url: str) -> None:
    client = TestClient(create_app(database_url), raise_server_exceptions=False)

    response = client.post(
        "/api/v1/candidates/CAN_MISSING/generate-plans",
        json={"operator": "tester", "adapter_mode": "rule_mock"},
    )

    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["success"] is False


def test_upstream_batches_api_proxies_latest_batches(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from ai_plan_app.api import routes

    captured: dict[str, Any] = {}

    class FakeSellerSpriteModuleClient:
        def list_batches(self, **kwargs: Any) -> dict[str, Any]:
            captured.update(kwargs)
            return {
                "items": [
                    {
                        "batch_id": "BAT_TEST_US_002",
                        "site_code": "US",
                        "store_name": "Test Store",
                        "brand_name": "TestBrand",
                        "owner_name": "阿星",
                        "owner_initials": "AX",
                        "batch_status": "collected",
                        "candidate_count": 2,
                        "collected_count": 2,
                        "created_at": "2026-06-24T00:00:00+00:00",
                        "updated_at": "2026-06-24T00:01:00+00:00",
                    }
                ],
                "page": kwargs["page"],
                "page_size": kwargs["page_size"],
                "total": 1,
            }

    monkeypatch.setattr(routes, "SellerSpriteModuleClient", lambda: FakeSellerSpriteModuleClient())

    data = _data(client.get("/api/v1/upstream/batches?page=1&page_size=20&sort_by=id&sort_order=desc&has_candidates=true"))

    assert data["items"][0]["batch_id"] == "BAT_TEST_US_002"
    assert captured["sort_by"] == "id"
    assert captured["sort_order"] == "desc"
    assert captured["has_candidates"] is True

def test_list_product_plans_api_uses_pagination(client: TestClient) -> None:
    data = _data(client.get("/api/v1/product-plans?page=1&page_size=10"))

    assert data["items"] == []
    assert data["page"] == 1
    assert data["page_size"] == 10
    assert data["total"] == 0


def test_prompt_config_api_persists(client: TestClient) -> None:
    initial = _data(client.get("/api/v1/prompt-configs/jingpu_ai_plan_v1"))
    updated_prompt = initial["system_prompt"] + "\n\n测试追加规则：优先输出轻小件。"

    updated = _data(
        client.put(
            "/api/v1/prompt-configs/jingpu_ai_plan_v1",
            json={
                "system_prompt": updated_prompt,
                "operator": "tester",
                "reason": "测试提示词持久化",
            },
        )
    )
    reread = _data(client.get("/api/v1/prompt-configs/jingpu_ai_plan_v1"))
    audit_logs = _data(client.get("/api/v1/audit-logs"))

    assert updated["system_prompt"] == updated_prompt
    assert reread["system_prompt"] == updated_prompt
    assert audit_logs["items"][0]["action_type"] == "update_prompt_config"


def test_prompt_config_repairs_double_encoded_chinese() -> None:
    corrupted = "你是AI提示词".encode("utf-8").decode("latin1").encode("utf-8").decode("latin1")

    assert repair_prompt_mojibake(corrupted) == "你是AI提示词"


def sample_candidate(*, competitor_pcs_count: str | None = "2pcs") -> UpstreamCandidate:
    return UpstreamCandidate(
        candidate_id="CAN_TEST_001",
        batch_id="BAT_TEST_US_001",
        competitor_asin="B0REALTEST",
        competitor_url="https://www.amazon.com/dp/B0REALTEST",
        competitor_title="Black Garden Flag 2 Pack Outdoor Banner",
        competitor_main_image_url="https://example.com/image.jpg",
        competitor_price=12.99,
        competitor_currency="USD",
        competitor_pcs_count=competitor_pcs_count,
        competitor_bsr_rank=12000,
        competitor_bsr_growth_rate=6.5,
        competitor_category_tree="Patio > Flags",
        monthly_sales=900,
        package_weight_g=60,
        raw_payload={"pkgVolumeWeights": 80},
        candidate_status="collected",
    )


def sample_batch() -> UpstreamBatch:
    return UpstreamBatch(
        batch_id="BAT_TEST_US_001",
        site_code="US",
        store_name="Test Store",
        brand_name="TestBrand",
        owner_name="阿星",
        owner_initials="AX",
    )


def _data(response) -> Any:
    assert response.status_code < 400, response.text
    body = response.json()
    assert body["success"] is True, body
    return body["data"]
