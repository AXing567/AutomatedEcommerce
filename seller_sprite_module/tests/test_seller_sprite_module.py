from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.core.database import get_connection, init_db
from app.core.schemas import CandidateInput, CreateBatchRequest, CreateCollectionTaskRequest, SelectionCriteria
from app.services import seller_sprite
from app.services.adapters import (
    SellerSpriteSelectionAdapter,
    SellerSpriteCollectionResult,
    candidate_from_sellersprite_row,
    parse_env_file,
    product_research_payload,
)


@pytest.fixture()
def database_url(tmp_path: Path) -> str:
    return f"sqlite:///{tmp_path / 'test.sqlite3'}"


@pytest.fixture()
def client(database_url: str) -> TestClient:
    app = create_app(database_url)
    with TestClient(app) as test_client:
        yield test_client


def test_create_batch_has_document_defaults(client: TestClient) -> None:
    batch = _create_batch(client)

    assert batch["batch_id"].startswith("BAT_")
    assert batch["batch_status"] == "created"
    assert batch["default_ad_rate"] == 0.15
    assert batch["profit_threshold"] == 0.10
    assert batch["default_purchase_quantity"] == 10


def test_collection_task_creates_candidates_and_task_success(client: TestClient) -> None:
    batch = _create_batch(client)
    task = _data(
        client.post(
            f"/api/v1/batches/{batch['batch_id']}/seller-sprite-collection-tasks",
            json={"operator": "tester", "mode": "mock", "mock_count": 3},
        )
    )

    assert task["task_status"] == "queued"
    final_task = _task_detail(client, task)
    assert final_task["task_status"] == "success"
    assert final_task["response_payload"]["saved_count"] == 3

    candidates = _items(client.get("/api/v1/candidates", params={"batch_id": batch["batch_id"]}))
    assert len(candidates) == 3
    assert all(candidate["candidate_status"] == "collected" for candidate in candidates)
    assert all(candidate["source_platform"] == "seller_sprite_mock" for candidate in candidates)
    assert candidates[0]["monthly_sales"] is not None
    assert candidates[0]["monthly_sales_growth_rate"] is not None
    assert candidates[0]["variation_count"] is not None
    assert candidates[0]["package_weight_g"] is not None
    assert candidates[0]["review_count"] is not None

    detail = _data(client.get(f"/api/v1/batches/{batch['batch_id']}"))
    assert detail["batch_status"] == "collected"
    assert detail["stats"]["candidate_count"] == 3


def test_incomplete_candidate_goes_to_exception_pool(client: TestClient) -> None:
    batch = _create_batch(client)
    task = _data(
        client.post(
            f"/api/v1/batches/{batch['batch_id']}/seller-sprite-collection-tasks",
            json={"operator": "tester", "mode": "mock", "mock_count": 2, "include_incomplete": True},
        )
    )

    assert task["task_status"] == "queued"
    assert _task_detail(client, task)["task_status"] == "success"

    candidates = _items(client.get("/api/v1/candidates", params={"batch_id": batch["batch_id"]}))
    assert {candidate["candidate_status"] for candidate in candidates} == {"collected", "data_incomplete"}

    exceptions = _items(client.get("/api/v1/exceptions"))
    assert exceptions[0]["exception_pool"] == "数据不完整池"
    assert exceptions[0]["exception_type"] == "CANDIDATE_REQUIRED_FIELD_MISSING"


def test_manual_import_is_idempotent_by_batch_and_asin(client: TestClient) -> None:
    batch = _create_batch(client)
    payload = {
        "batch_id": batch["batch_id"],
        "candidates": [
            {
                "competitor_asin": "B0IDEMPOTENT",
                "competitor_url": "https://www.amazon.com/dp/B0IDEMPOTENT",
                "competitor_title": "First Title",
                "competitor_main_image_url": "https://example.com/first.jpg",
            }
        ],
    }
    first = _data(client.post("/api/v1/candidates/import", json=payload))[0]
    payload["candidates"][0]["competitor_title"] = "Updated Title"
    second = _data(client.post("/api/v1/candidates/import", json=payload))[0]

    assert first["candidate_id"] == second["candidate_id"]
    assert second["competitor_title"] == "Updated Title"

    candidates = _items(client.get("/api/v1/candidates", params={"batch_id": batch["batch_id"]}))
    assert len(candidates) == 1


def test_manual_import_derives_dimensions_from_raw_payload(client: TestClient) -> None:
    batch = _create_batch(client)
    imported = _data(
        client.post(
            "/api/v1/candidates/import",
            json={
                "batch_id": batch["batch_id"],
                "candidates": [
                    {
                        "competitor_asin": "B0DIMRAW",
                        "competitor_url": "https://www.amazon.com/dp/B0DIMRAW",
                        "competitor_title": "Dimension Raw Product",
                        "competitor_main_image_url": "https://example.com/dim.jpg",
                        "raw_payload": {
                            "dimensions": '18"L x 12"W',
                            "pkgDimensions": "11.8 x 9.1 x 0.4 inches",
                        },
                    }
                ],
            },
        )
    )[0]

    detail = _data(client.get(f"/api/v1/candidates/{imported['candidate_id']}"))

    assert detail["competitor_length_cm"] == pytest.approx(45.72)
    assert detail["competitor_width_cm"] == pytest.approx(30.48)
    assert detail["competitor_height_cm"] is None
    assert detail["package_length_cm"] == pytest.approx(29.972)
    assert detail["package_width_cm"] == pytest.approx(23.114)
    assert detail["package_height_cm"] == pytest.approx(1.016)


def test_frontend_home_renders_selection_module(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "卖家精灵选品模块" in response.text
    assert "创建真实采集任务" in response.text
    assert "用户批次信息" in response.text
    assert "用户自身站点" in response.text
    assert "卖家精灵查询范围" in response.text
    assert "卖家精灵筛选站点" in response.text
    assert "卖家精灵类目 / nodeIdPath（可选）" in response.text
    assert "抓取页数" in response.text
    assert "每页数量" in response.text
    assert "卖家精灵高级参数" not in response.text
    assert "类目表" not in response.text
    assert "月份参数" not in response.text
    assert "类目候选序号" not in response.text
    assert "凭证文件" not in response.text
    assert "强制重新登录" not in response.text
    assert "新品月份范围" not in response.text
    assert "卖家精灵筛选指标" in response.text
    assert "展开指标" in response.text
    assert "月销量增长率" in response.text
    assert "包装尺寸" in response.text
    assert "近3个月" in response.text
    assert "排除关键词" in response.text
    assert "卖家所属地" in response.text
    assert "排除品牌" in response.text
    assert "排除卖家" in response.text
    assert "配送方式" in response.text
    assert "BSR增长数" in response.text
    assert "BSR增长率" in response.text
    assert "查看历史批次" in response.text
    assert "历史批次" in response.text
    assert "暂无批次记录" in response.text


def test_collection_tasks_can_be_listed(client: TestClient) -> None:
    batch = _create_batch(client)
    task = _data(
        client.post(
            f"/api/v1/batches/{batch['batch_id']}/seller-sprite-collection-tasks",
            json={"operator": "tester", "mode": "mock", "mock_count": 1},
        )
    )

    tasks = _items(client.get("/api/v1/seller-sprite/collection-tasks", params={"batch_id": batch["batch_id"]}))

    assert [item["integration_task_id"] for item in tasks] == [task["integration_task_id"]]


def test_list_endpoints_support_document_pagination_and_filters(client: TestClient) -> None:
    au_batch = _create_batch(client)
    us_payload = _batch_payload()
    us_payload["site_code"] = "US"
    us_payload["owner_name"] = "Beta"
    us_payload["owner_initials"] = "BT"
    _data(client.post("/api/v1/batches", json=us_payload))

    batches = _data(client.get("/api/v1/batches", params={"site_code": "AU", "owner_initials": "AX", "page_size": 1}))

    assert batches["total"] == 1
    assert batches["items"][0]["batch_id"] == au_batch["batch_id"]


def test_batch_list_supports_ai_dropdown_contract(client: TestClient) -> None:
    empty_batch = _create_batch(client)
    ready_payload = _batch_payload()
    ready_payload["site_code"] = "US"
    ready_payload["store_name"] = "AI Store"
    ready_payload["owner_name"] = "Guan Xinxing"
    ready_payload["owner_initials"] = "GXX"
    ready_batch = _data(client.post("/api/v1/batches", json=ready_payload))
    _data(
        client.post(
            f"/api/v1/batches/{ready_batch['batch_id']}/seller-sprite-collection-tasks",
            json={"operator": "tester", "mode": "mock", "mock_count": 2},
        )
    )

    batches = _data(
        client.get(
            "/api/v1/batches",
            params={"page": 1, "page_size": 20, "sort_by": "id", "sort_order": "desc", "has_candidates": "true"},
        )
    )

    assert batches["page"] == 1
    assert batches["page_size"] == 20
    assert batches["total"] == 1
    item = batches["items"][0]
    assert item["batch_id"] == ready_batch["batch_id"]
    assert item["batch_id"] != empty_batch["batch_id"]
    assert item["site_code"] == "US"
    assert item["store_name"] == "AI Store"
    assert item["brand_name"] == ready_batch["brand_name"]
    assert item["owner_name"] == "Guan Xinxing"
    assert item["owner_initials"] == "GXX"
    assert item["batch_status"] == "collected"
    assert item["candidate_count"] == 2
    assert item["collected_count"] == 2
    assert item["created_at"]
    assert item["updated_at"]


def test_batch_list_can_filter_by_status_and_candidate_presence(client: TestClient) -> None:
    created_batch = _create_batch(client)
    collected_batch = _create_batch(client)
    _data(
        client.post(
            f"/api/v1/batches/{collected_batch['batch_id']}/seller-sprite-collection-tasks",
            json={"operator": "tester", "mode": "mock", "mock_count": 1},
        )
    )

    collected = _data(client.get("/api/v1/batches", params={"batch_status": "collected", "has_candidates": "true"}))
    created = _data(client.get("/api/v1/batches", params={"batch_status": "created"}))

    assert [item["batch_id"] for item in collected["items"]] == [collected_batch["batch_id"]]
    assert created["total"] == 1
    assert created["items"][0]["batch_id"] == created_batch["batch_id"]


def test_collection_task_creation_is_idempotent(client: TestClient) -> None:
    batch = _create_batch(client)
    headers = {"X-Idempotency-Key": "SS_TEST_IDEMPOTENT"}
    payload = {"operator": "tester", "mode": "mock", "mock_count": 1}

    first = _data(client.post(f"/api/v1/batches/{batch['batch_id']}/seller-sprite-collection-tasks", json=payload, headers=headers))
    second = _data(client.post(f"/api/v1/batches/{batch['batch_id']}/seller-sprite-collection-tasks", json=payload, headers=headers))

    assert first["integration_task_id"] == second["integration_task_id"]
    assert second["collection_task_id"] == first["collection_task_id"]


def test_exception_detail_resolve_and_reopen(client: TestClient) -> None:
    batch = _create_batch(client)
    _data(
        client.post(
            "/api/v1/candidates/import",
            json={
                "batch_id": batch["batch_id"],
                "candidates": [
                    {
                        "competitor_asin": "B0INCOMPLETE",
                        "competitor_url": "https://www.amazon.com/dp/B0INCOMPLETE",
                        "competitor_title": "Incomplete",
                    }
                ],
            },
        )
    )
    exception = _items(client.get("/api/v1/exceptions", params={"exception_type": "CANDIDATE_REQUIRED_FIELD_MISSING"}))[0]

    detail = _data(client.get(f"/api/v1/exceptions/{exception['exception_id']}"))
    resolved = _data(
        client.post(
            f"/api/v1/exceptions/{exception['exception_id']}/resolve",
            json={"operator": "tester", "resolved_action": "manual_fix", "resolved_reason": "已人工确认"},
        )
    )
    reopened = _data(
        client.post(
            f"/api/v1/exceptions/{exception['exception_id']}/reopen",
            json={"operator": "tester", "reopen_reason": "需要重新处理"},
        )
    )

    assert detail["exception_id"] == exception["exception_id"]
    assert resolved["handling_status"] == "resolved"
    assert reopened["handling_status"] == "open"


def test_seller_sprite_callback_saves_candidates(client: TestClient) -> None:
    batch = _create_batch(client)
    task = _data(
        client.post(
            f"/api/v1/batches/{batch['batch_id']}/seller-sprite-collection-tasks",
            json={"operator": "tester", "mode": "mock", "mock_count": 1},
            headers={"X-Idempotency-Key": "SS_CALLBACK_TASK"},
        )
    )
    callback = _data(
        client.post(
            "/api/v1/callbacks/seller-sprite/candidates-collected",
            json={
                "collection_task_id": task["collection_task_id"],
                "batch_id": batch["batch_id"],
                "status": "success",
                "items": [
                    {
                        "competitor_asin": "B0CALLBACK1",
                        "competitor_url": "https://www.amazon.com/dp/B0CALLBACK1",
                        "competitor_title": "Callback Product",
                        "competitor_main_image_url": "https://example.com/callback.jpg",
                    }
                ],
            },
        )
    )

    candidates = _items(client.get("/api/v1/candidates", params={"batch_id": batch["batch_id"], "sort_order": "asc"}))

    assert callback["saved_count"] == 1
    assert any(candidate["competitor_asin"] == "B0CALLBACK1" for candidate in candidates)


def test_frontend_home_shows_latest_batch_candidates_only(client: TestClient) -> None:
    first_payload = _batch_payload()
    first_payload["site_code"] = "US"
    first_batch = _data(client.post("/api/v1/batches", json=first_payload))
    _data(
        client.post(
            f"/api/v1/batches/{first_batch['batch_id']}/seller-sprite-collection-tasks",
            json={"operator": "tester", "mode": "mock", "mock_count": 1},
        )
    )
    second_batch = _create_batch(client)
    _data(
        client.post(
            f"/api/v1/batches/{second_batch['batch_id']}/seller-sprite-collection-tasks",
            json={"operator": "tester", "mode": "mock", "mock_count": 2},
        )
    )

    response = client.get("/")

    assert response.status_code == 200
    assert "B0SSUS0001" not in response.text
    assert "B0SSAU0001" in response.text
    assert "B0SSAU0002" in response.text


def test_real_mode_without_credentials_records_failed_task(client: TestClient) -> None:
    batch = _create_batch(client)
    task = _data(
        client.post(
            f"/api/v1/batches/{batch['batch_id']}/seller-sprite-collection-tasks",
            json={"operator": "tester", "mode": "real", "credential_file": "C:\\does-not-exist\\seller_sprite.md"},
        )
    )

    assert task["task_status"] == "queued"
    final_task = _task_detail(client, task)
    assert final_task["task_status"] == "failed"
    assert "凭证文件不存在" in final_task["error_message"]

    exceptions = _items(client.get("/api/v1/exceptions"))
    assert exceptions[0]["exception_pool"] == "数据采集失败池"
    assert exceptions[0]["exception_type"] == "SELLER_SPRITE_AUTH_FAILED"


def test_parse_credential_file_supports_cn_labels(tmp_path: Path) -> None:
    path = tmp_path / "account.md"
    path.write_text("账：user@example.com\n密：secret-value\n", encoding="utf-8")

    email, password = parse_env_file(path)

    assert email == "user@example.com"
    assert password == "secret-value"


def test_sellersprite_row_maps_growth_fields() -> None:
    candidate = candidate_from_sellersprite_row(
        {
            "asin": "B0REALFIELD",
            "title": "Real Field Product",
            "imageUrl": "https://example.com/image.jpg",
            "price": "18.99",
            "totalSales": "1200",
            "total_units_growth": "0.07",
            "totalRevenue": "22788",
            "variations": "3",
            "pkgWeights": "120.5",
            "bsr_rank": "90000",
            "bsr_rank_cv": "160",
            "bsr_rank_cr": "0.025",
        },
        site_code="US",
        category={"label": "Home"},
    )

    assert candidate.monthly_sales == 1200
    assert candidate.monthly_sales_growth_rate == pytest.approx(7)
    assert candidate.variation_count == 3
    assert candidate.package_weight_g == 120.5
    assert candidate.competitor_bsr_rank == 90000
    assert candidate.competitor_bsr_growth_value == 160
    assert candidate.competitor_bsr_growth_rate == pytest.approx(2.5)


def test_sellersprite_row_maps_product_and_package_dimensions() -> None:
    candidate = candidate_from_sellersprite_row(
        {
            "asin": "B0DIMENSION",
            "title": "Dimension Product",
            "dimensions": "7.24 x 2.87 x 0.31 inches",
            "pkgDimensions": "7.2 x 2.9 x 0.3 inches",
        },
        site_code="US",
        category={},
    )

    assert candidate.competitor_length_cm == pytest.approx(18.3896)
    assert candidate.competitor_width_cm == pytest.approx(7.2898)
    assert candidate.competitor_height_cm == pytest.approx(0.7874)
    assert candidate.package_length_cm == pytest.approx(18.288)
    assert candidate.package_width_cm == pytest.approx(7.366)
    assert candidate.package_height_cm == pytest.approx(0.762)


def test_sellersprite_row_currency_uses_market_not_user_site() -> None:
    candidate = candidate_from_sellersprite_row(
        {
            "asin": "B0USMARKET",
            "title": "US Market Product",
            "averagePrice": "12.49",
            "marketId": 1,
        },
        site_code="AU",
        market_id="1",
        category={},
    )

    assert candidate.competitor_price == 12.49
    assert candidate.competitor_currency == "USD"
    assert candidate.competitor_url == "https://www.amazon.com/dp/B0USMARKET"


def test_sellersprite_row_currency_maps_marketplace_suffixes() -> None:
    cases = [
        ("UKB0MARKET01", "3", "GBP", "https://www.amazon.co.uk/dp/B0MARKET01"),
        ("AUB0MARKET02", "111172", "AUD", "https://www.amazon.com.au/dp/B0MARKET02"),
        ("CAB0MARKET03", "7", "CAD", "https://www.amazon.ca/dp/B0MARKET03"),
        ("DEB0MARKET04", "4", "EUR", "https://www.amazon.de/dp/B0MARKET04"),
        ("JPB0MARKET05", "6", "JPY", "https://www.amazon.co.jp/dp/B0MARKET05"),
    ]

    for row_id, market_id, currency, url in cases:
        candidate = candidate_from_sellersprite_row(
            {
                "id": row_id,
                "asin": row_id[2:],
                "title": "Marketplace Product",
                "price": "9.99",
            },
            site_code="US",
            market_id=market_id,
            category={},
        )

        assert candidate.competitor_currency == currency
        assert candidate.competitor_url == url


def test_sellersprite_row_keeps_explicit_currency() -> None:
    candidate = candidate_from_sellersprite_row(
        {
            "asin": "B0EXPLICIT",
            "title": "Explicit Currency Product",
            "price": "9.99",
            "currency": "gbp",
            "marketId": 1,
        },
        site_code="US",
        market_id="1",
        category={},
    )

    assert candidate.competitor_currency == "GBP"


def test_sellersprite_row_maps_product_research_display_fields() -> None:
    candidate = candidate_from_sellersprite_row(
        {
            "asin": "B0DISPLAY",
            "title": "Display Product",
            "averagePrice": "8.08",
            "totalUnits": "3724",
            "totalAmount": "30089.92",
            "totalUnitsGrowth": "141.94",
            "bsrRank": "1036",
            "bsrRankCv": "1099",
            "bsrRankCr": "51.48",
            "pkgWeight": "0.11 pounds",
            "availableDate": "1776729600000",
            "nodeLabelPath": "Patio, Lawn & Garden > Outdoor Decor > Flags",
        },
        site_code="US",
        market_id="1",
        category={},
    )

    assert candidate.competitor_price == 8.08
    assert candidate.monthly_sales == 3724
    assert candidate.monthly_revenue == 30089.92
    assert candidate.monthly_sales_growth_rate == pytest.approx(141.94)
    assert candidate.competitor_bsr_rank == 1036
    assert candidate.competitor_bsr_growth_value == 1099
    assert candidate.competitor_bsr_growth_rate == pytest.approx(51.48)
    assert candidate.package_weight_g == pytest.approx(49.895, abs=0.01)
    assert candidate.listing_date == "2026-04-21"
    assert candidate.competitor_category_tree == "Patio, Lawn & Garden > Outdoor Decor > Flags"


def test_product_research_payload_matches_sellersprite_page_defaults() -> None:
    payload = product_research_payload(
        criteria=SelectionCriteria(),
        market_code="COM",
        month_name="bsr_sales_nearly",
        page=1,
        size=50,
        node_id_paths=[],
    )

    assert payload["order"] == {"field": "amz_unit", "desc": True}
    assert payload["symbolFlag"] is False
    assert payload["selectType"] == "2"
    assert "video" not in payload
    assert payload["pkgDimensionTypeList"] == ["SS"]
    assert payload["sellerNationList"] == ["CN"]
    assert payload["sellerTypes"] == ["FBA", "FBM"]
    assert payload["lowPrice"] == "N"
    assert payload["minSales"] == 600
    assert payload["maxSales"] == 50000
    assert payload["maxRanking"] == 100000
    assert payload["minRankingCv"] == 100
    assert payload["minRankingCr"] == 2
    assert payload["putawayMonth"] == "3"


def test_product_research_payload_maps_video_like_sellersprite_page() -> None:
    criteria = SelectionCriteria(main_image_video="has_video", package_size_tiers=["small_oversize"])
    payload = product_research_payload(
        criteria=criteria,
        market_code="COM",
        month_name="bsr_sales_nearly",
        page=1,
        size=50,
        node_id_paths=[],
    )

    assert payload["video"] == "Y"
    assert payload["pkgDimensionTypeList"] == ["SB"]


def test_product_research_payload_maps_eu_package_sizes() -> None:
    criteria = SelectionCriteria(package_size_tiers=["small_standard", "small_oversize"])
    payload = product_research_payload(
        criteria=criteria,
        market_code="UK",
        month_name="bsr_sales_nearly",
        page=1,
        size=50,
        node_id_paths=[],
    )

    assert payload["pkgDimensionTypeList"] == ["SL", "SM"]


def test_product_research_collect_uses_sellersprite_minimum_page_size() -> None:
    class FixedClient:
        def __init__(self) -> None:
            self.payloads: list[dict[str, Any]] = []

        def post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            self.payloads.append(payload)
            rows = [
                {
                    "asin": f"B0REAL{i:04d}",
                    "title": f"Real Product {i}",
                    "imageUrl": "https://example.com/image.jpg",
                    "price": 12,
                    "totalSales": 900,
                    "total_units_growth": 6,
                    "bsrRank": 90000,
                    "bsrRankCv": 110,
                    "bsrRankCr": 3,
                }
                for i in range(60)
            ]
            return {"code": "OK", "data": {"items": rows, "total": 60}, "success": True}

    client = FixedClient()
    adapter = SellerSpriteSelectionAdapter(client=client)  # type: ignore[arg-type]

    result = adapter.collect_product_research(
        site_code="US",
        keyword_or_node="",
        market_id="1",
        table="bsr_sales_nearly",
        page_count=1,
        page_size=50,
        top_n=50,
        select_index=0,
        criteria=SelectionCriteria(),
    )

    assert client.payloads[0]["size"] == 60
    assert result.meta["page_size"] == 50
    assert result.meta["request_page_size"] == 60
    assert len(result.candidates) == 50


def test_collection_task_filters_by_selection_criteria(database_url: str) -> None:
    class FixedAdapter:
        def collect_candidates(self, **_: Any) -> SellerSpriteCollectionResult:
            return SellerSpriteCollectionResult(
                candidates=[
                    CandidateInput(
                        competitor_asin="B0PASS",
                        competitor_url="https://www.amazon.com/dp/B0PASS",
                        competitor_title="Pass Product",
                        competitor_main_image_url="https://example.com/pass.jpg",
                        competitor_price=12,
                        monthly_sales=900,
                        monthly_sales_growth_rate=6,
                        variation_count=2,
                        package_weight_g=80,
                        competitor_bsr_rank=80000,
                        competitor_bsr_growth_value=130,
                        competitor_bsr_growth_rate=3,
                        source_platform="seller_sprite",
                    ),
                    CandidateInput(
                        competitor_asin="B0FAILPRICE",
                        competitor_url="https://www.amazon.com/dp/B0FAILPRICE",
                        competitor_title="Fail Product",
                        competitor_main_image_url="https://example.com/fail.jpg",
                        competitor_price=45,
                        monthly_sales=900,
                        monthly_sales_growth_rate=6,
                        variation_count=2,
                        package_weight_g=80,
                        competitor_bsr_rank=80000,
                        competitor_bsr_growth_value=130,
                        competitor_bsr_growth_rate=3,
                        source_platform="seller_sprite",
                    ),
                ],
                raw_count=2,
                meta={"mode": "fixed"},
            )

    init_db(database_url)
    with get_connection(database_url) as conn:
        batch = seller_sprite.create_batch(
            conn,
            payload=CreateBatchRequest(**_batch_payload()),
        )
        task = seller_sprite.create_collection_task(
            conn,
            batch["batch_id"],
            CreateCollectionTaskRequest(operator="tester", mode="mock"),
            adapter=FixedAdapter(),
        )
        conn.commit()

    assert task["task_status"] == "success"
    assert task["response_payload"]["raw_count"] == 2
    assert task["response_payload"]["saved_count"] == 1
    assert task["response_payload"]["filtered_out_count"] == 1
    assert "价格高于30.0" in task["response_payload"]["filtered_reason_counts"]

    with get_connection(database_url) as conn:
        candidates = seller_sprite.list_candidates(conn, batch_id=batch["batch_id"])

    assert [candidate["competitor_asin"] for candidate in candidates] == ["B0PASS"]


def _create_batch(client: TestClient) -> dict[str, Any]:
    return _data(
        client.post(
            "/api/v1/batches",
            json=_batch_payload(),
        )
    )


def _batch_payload() -> dict[str, Any]:
    return {
        "site_code": "AU",
        "store_name": "Test Store",
        "brand_name": "TestBrand",
        "owner_name": "AXing",
        "owner_initials": "AX",
        "selection_criteria": {"category": "home"},
    }


def _data(response) -> Any:
    assert response.status_code < 400, response.text
    body = response.json()
    assert body["success"] is True, body
    return body["data"]


def _items(response) -> list[dict[str, Any]]:
    data = _data(response)
    assert set(data) >= {"items", "page", "page_size", "total"}
    return data["items"]


def _task_detail(client: TestClient, task: dict[str, Any]) -> dict[str, Any]:
    return _data(client.get(f"/api/v1/seller-sprite/collection-tasks/{task['integration_task_id']}"))
