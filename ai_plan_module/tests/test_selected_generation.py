from __future__ import annotations

from pathlib import Path
from typing import Any

from ai_plan_app.core.database import get_connection, init_db
from ai_plan_app.core.schemas import GenerateSelectedPlansRequest, UpstreamBatch, UpstreamCandidate
from ai_plan_app.services.plans import generate_plans_for_selected_candidates


class MultiCandidateUpstreamClient:
    base_url = "http://seller-module.test"

    def __init__(self) -> None:
        self.batch = UpstreamBatch(
            batch_id="BAT_TEST_US_001",
            site_code="US",
            store_name="Test Store",
            brand_name="TestBrand",
            owner_name="Alex",
            owner_initials="AX",
        )
        self.other_batch = UpstreamBatch(
            batch_id="BAT_OTHER_US_001",
            site_code="US",
            store_name="Other Store",
            brand_name="OtherBrand",
            owner_name="Alex",
            owner_initials="AX",
        )
        self.candidates = {
            "CAN_TEST_001": self._candidate("CAN_TEST_001", self.batch.batch_id, "B0TEST001", "Black Garden Flag Outdoor Banner"),
            "CAN_TEST_002": self._candidate("CAN_TEST_002", self.batch.batch_id, "B0TEST002", "Patriotic Star Garland Red White Blue"),
            "CAN_OTHER_001": self._candidate("CAN_OTHER_001", self.other_batch.batch_id, "B0OTHER01", "Garage Door Opener Remote"),
        }

    def get_candidate(self, candidate_id: str) -> UpstreamCandidate:
        return self.candidates[candidate_id]

    def get_batch(self, batch_id: str) -> UpstreamBatch:
        return self.batch if batch_id == self.batch.batch_id else self.other_batch

    def _candidate(self, candidate_id: str, batch_id: str, asin: str, title: str) -> UpstreamCandidate:
        return UpstreamCandidate(
            candidate_id=candidate_id,
            batch_id=batch_id,
            competitor_asin=asin,
            competitor_url=f"https://www.amazon.com/dp/{asin}",
            competitor_title=title,
            competitor_main_image_url="https://example.com/image.jpg",
            competitor_price=12.99,
            competitor_currency="USD",
            competitor_pcs_count="1pc",
            competitor_bsr_rank=12000,
            competitor_bsr_growth_rate=6.5,
            competitor_category_tree="Patio > Flags",
            monthly_sales=900,
            package_weight_g=60,
            raw_payload={"pkgVolumeWeights": 80},
            candidate_status="collected",
        )


def test_generate_selected_candidates_dedupes_and_keeps_partial_errors(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'selected.sqlite3'}"
    init_db(database_url)
    upstream_client = MultiCandidateUpstreamClient()

    with get_connection(database_url) as conn:
        result = generate_plans_for_selected_candidates(
            conn,
            "BAT_TEST_US_001",
            GenerateSelectedPlansRequest(
                operator="tester",
                adapter_mode="rule_mock",
                candidate_ids=["CAN_TEST_001", "CAN_TEST_001", "CAN_TEST_002", "CAN_OTHER_001"],
            ),
            upstream_client=upstream_client,
        )
        saved_count = conn.execute("SELECT COUNT(*) AS total FROM product_plans").fetchone()["total"]
        conn.commit()

    assert result["requested_count"] == 3
    assert result["processed_count"] == 3
    assert result["created_count"] == 2
    assert saved_count == 2
    assert {plan["candidate_id"] for plan in result["plans"]} == {"CAN_TEST_001", "CAN_TEST_002"}
    assert result["errors"][0]["candidate_id"] == "CAN_OTHER_001"
    assert result["errors"][0]["message"] == "候选品不属于当前批次"
