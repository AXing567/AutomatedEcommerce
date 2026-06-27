from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from ai_plan_app.core.database import get_connection, init_db
from ai_plan_app.core.schemas import PlanActionRequest
from ai_plan_app.services.ids import generate_business_id
from ai_plan_app.services.plans import delete_product_plan


def test_plan_id_generation_skips_existing_ids_after_deletions(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'ids.sqlite3'}"
    init_db(database_url)

    with get_connection(database_url) as conn:
        for number in range(1, 33):
            _insert_minimal_product_plan(conn, f"PLAN_TEST_US_001_{number:04d}")
        conn.execute("DELETE FROM product_plans WHERE plan_id IN (?, ?)", ("PLAN_TEST_US_001_0028", "PLAN_TEST_US_001_0030"))
        conn.commit()

        next_id = generate_business_id(conn, "product_plans", batch_id="BAT_TEST_US_001")

    assert next_id == "PLAN_TEST_US_001_0033"


def test_delete_plan_skips_existing_audit_ids_after_deletions(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'delete.sqlite3'}"
    init_db(database_url)

    with get_connection(database_url) as conn:
        _insert_minimal_product_plan(conn, "PLAN_TEST_US_001_0001")
        today = datetime.now(UTC).strftime("%Y%m%d")
        for number in range(1, 5):
            _insert_minimal_audit_log(conn, f"AUDIT_{today}_00000{number}")
        conn.execute("DELETE FROM audit_logs WHERE audit_log_id = ?", (f"AUDIT_{today}_000003",))
        conn.commit()

        result = delete_product_plan(conn, "PLAN_TEST_US_001_0001", PlanActionRequest(operator="tester", reason="测试删除"))
        remaining = conn.execute("SELECT COUNT(*) AS total FROM product_plans WHERE plan_id = ?", ("PLAN_TEST_US_001_0001",)).fetchone()["total"]
        audit_log = conn.execute("SELECT audit_log_id FROM audit_logs ORDER BY id DESC LIMIT 1").fetchone()["audit_log_id"]
        conn.commit()

    assert result["deleted"] is True
    assert remaining == 0
    assert audit_log == f"AUDIT_{today}_000005"


def _insert_minimal_product_plan(conn, plan_id: str) -> None:
    conn.execute(
        """
        INSERT INTO product_plans (
            plan_id, candidate_id, batch_id, source_module_base_url,
            candidate_snapshot, batch_snapshot, our_pcs_count, our_listing_price,
            our_listing_currency, sku_draft, product_name_draft,
            estimated_purchase_price_tag, estimated_weight_tag, estimated_volume_tag,
            ai_raw_output, plan_status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, '{}', '{}', ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?, ?)
        """,
        (
            plan_id,
            "CAN_TEST_001",
            "BAT_TEST_US_001",
            "http://seller-module.test",
            "1pc",
            9.99,
            "USD",
            "AX-Test-Product-1pc",
            "阿星-测试商品-1pc",
            "excellent",
            "excellent",
            "excellent",
            "ai_passed",
            "2026-06-25T00:00:00+00:00",
            "2026-06-25T00:00:00+00:00",
        ),
    )


def _insert_minimal_audit_log(conn, audit_log_id: str) -> None:
    conn.execute(
        """
        INSERT INTO audit_logs (
            audit_log_id, operator_name, action_type, related_object_type,
            related_object_id, field_name, old_value, new_value, action_reason, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            audit_log_id,
            "tester",
            "seed",
            "ProductPlan",
            "PLAN_TEST_US_001_0001",
            "plan_status",
            None,
            "ai_passed",
            "seed audit",
            "2026-06-25T00:00:00+00:00",
        ),
    )
