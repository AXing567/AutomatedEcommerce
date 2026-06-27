from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from compliance_app.core.database import get_connection
from compliance_app.core.schemas import BatchRiskCandidateQuery, BatchRiskCheckRequest, RiskCheckRequest
from compliance_app.services import risk
from compliance_app.services.upstream import AIPlanModuleClient


def list_risk_candidates(
    conn: sqlite3.Connection,
    batch_id: str,
    query: BatchRiskCandidateQuery,
    *,
    upstream_client: AIPlanModuleClient | None = None,
) -> dict[str, Any]:
    upstream_client = upstream_client or AIPlanModuleClient()
    upstream_items = _fetch_product_plans(upstream_client, batch_id=batch_id, query=query)
    plan_ids = [item.get("plan_id") for item in upstream_items if item.get("plan_id")]
    states = _load_plan_states(conn, plan_ids)
    items: list[dict[str, Any]] = []
    for plan in upstream_items:
        item = product_plan_to_risk_candidate(plan)
        state = states.get(item["plan_id"])
        item["risk_state"] = state
        item["risk_bucket"] = classify_risk_bucket(state)
        if query.include_checked or item["risk_bucket"] == "pending":
            items.append(item)
    counts = {key: 0 for key in ("pending", "passed", "review_pending", "blocked")}
    for item in items:
        counts[item["risk_bucket"]] = counts.get(item["risk_bucket"], 0) + 1
    return {
        "batch_id": batch_id,
        "upstream_base_url": upstream_client.base_url,
        "plan_status": query.plan_status,
        "items": items,
        "counts": counts,
        "total": len(items),
        "upstream_total": len(upstream_items),
    }


def run_batch_risk_check(
    conn: sqlite3.Connection,
    batch_id: str,
    payload: BatchRiskCheckRequest,
    *,
    database_url: str | None = None,
    upstream_client: AIPlanModuleClient | None = None,
) -> dict[str, Any]:
    candidates = list_risk_candidates(
        conn,
        batch_id,
        BatchRiskCandidateQuery(
            plan_status=payload.plan_status,
            page_size=payload.page_size,
            max_plans=payload.max_plans,
            include_checked=True,
        ),
        upstream_client=upstream_client,
    )
    targets = [
        item
        for item in candidates["items"]
        if payload.recheck_checked or item.get("risk_bucket") == "pending"
    ]
    if not targets:
        candidates["batch_check"] = {
            "requested": 0,
            "succeeded": 0,
            "failed": 0,
            "skipped": candidates["total"],
            "concurrency": payload.concurrency,
            "operator": payload.operator,
            "recheck_checked": payload.recheck_checked,
            "results": [],
        }
        return candidates

    max_workers = min(payload.concurrency, len(targets))
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {
            executor.submit(
                _run_one_risk_check,
                item,
                payload,
                database_url,
            ): item
            for item in targets
        }
        for future in as_completed(future_map):
            item = future_map[future]
            try:
                worker_result = future.result()
                check_result = worker_result["risk_check"]
                state = worker_result["risk_state"]
                item["risk_state"] = state
                item["risk_bucket"] = classify_risk_bucket(state)
                results.append(
                    {
                        "plan_id": item["plan_id"],
                        "candidate_id": item["candidate_id"],
                        "ok": True,
                        "risk_check": check_result,
                        "risk_bucket": item["risk_bucket"],
                    }
                )
            except Exception as exc:  # pragma: no cover - details are asserted through API smoke coverage.
                item["risk_state"] = {
                    "risk_review_status": "failed",
                    "risk_reason": str(exc),
                    "listing_allowed": False,
                }
                item["risk_bucket"] = "blocked"
                results.append(
                    {
                        "plan_id": item["plan_id"],
                        "candidate_id": item["candidate_id"],
                        "ok": False,
                        "error": str(exc),
                        "risk_bucket": "blocked",
                    }
                )

    candidates["counts"] = _count_buckets(candidates["items"])
    candidates["batch_check"] = {
        "requested": len(targets),
        "succeeded": sum(1 for result in results if result["ok"]),
        "failed": sum(1 for result in results if not result["ok"]),
        "skipped": max(0, candidates["total"] - len(targets)),
        "concurrency": max_workers,
        "operator": payload.operator,
        "recheck_checked": payload.recheck_checked,
        "results": sorted(results, key=lambda result: result["plan_id"]),
    }
    return candidates


def product_plan_to_risk_candidate(plan: dict[str, Any]) -> dict[str, Any]:
    candidate = plan.get("candidate_snapshot") or {}
    bullets = candidate.get("competitor_bullet_points") or []
    if isinstance(bullets, str):
        bullets = [bullets]
    return {
        "plan_id": plan["plan_id"],
        "candidate_id": plan["candidate_id"],
        "batch_id": plan.get("batch_id"),
        "plan_status": plan.get("plan_status"),
        "competitor_asin": candidate.get("competitor_asin") or plan.get("competitor_asin"),
        "competitor_title": candidate.get("competitor_title") or plan.get("competitor_title") or "",
        "competitor_brand": candidate.get("competitor_brand") or plan.get("competitor_brand"),
        "competitor_category_tree": candidate.get("competitor_category_tree") or plan.get("competitor_category_tree"),
        "competitor_bullet_points": bullets,
        "competitor_main_image_url": candidate.get("competitor_main_image_url") or plan.get("competitor_main_image_url") or "",
        "sku_draft": plan.get("sku_draft"),
        "product_name_draft": plan.get("product_name_draft"),
        "our_pcs_count": plan.get("our_pcs_count"),
        "our_listing_price": plan.get("our_listing_price"),
        "our_listing_currency": plan.get("our_listing_currency"),
    }


def classify_risk_bucket(state: dict[str, Any] | None) -> str:
    if not state:
        return "pending"
    if state.get("risk_review_status") == "rejected" or state.get("plan_status") == "manual_rejected":
        return "blocked"
    if state.get("risk_review_status") == "pending":
        return "review_pending"
    if state.get("risk_review_status") == "approved":
        return "passed"
    if state.get("compliance_result") == "pass" and state.get("ip_risk_level") == "low":
        return "passed"
    if state.get("compliance_result") == "reject" or state.get("ip_risk_level") == "high":
        return "blocked"
    return "review_pending"


def _fetch_product_plans(upstream_client: AIPlanModuleClient, *, batch_id: str, query: BatchRiskCandidateQuery) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page = 1
    while len(items) < query.max_plans:
        data = upstream_client.list_product_plans(
            batch_id=batch_id,
            plan_status=query.plan_status,
            page=page,
            page_size=query.page_size,
            sort_by="id",
            sort_order="asc",
        )
        page_items = data.get("items") or []
        if not page_items:
            break
        remaining = query.max_plans - len(items)
        items.extend(page_items[:remaining])
        if len(page_items) < query.page_size:
            break
        page += 1
    return items


def _load_plan_states(conn: sqlite3.Connection, plan_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not plan_ids:
        return {}
    placeholders = ",".join("?" for _ in plan_ids)
    rows = conn.execute(f"SELECT * FROM plan_risk_states WHERE plan_id IN ({placeholders})", tuple(plan_ids)).fetchall()
    from compliance_app.core.database import row_to_dict

    states: dict[str, dict[str, Any]] = {}
    for row in rows:
        state = row_to_dict(row) or {}
        states[state["plan_id"]] = state
    return states


def _run_one_risk_check(item: dict[str, Any], payload: BatchRiskCheckRequest, database_url: str | None) -> dict[str, Any]:
    request = RiskCheckRequest(
        plan_id=item["plan_id"],
        candidate_id=item["candidate_id"],
        competitor_title=item.get("competitor_title") or item.get("sku_draft") or item["plan_id"],
        competitor_brand=item.get("competitor_brand"),
        competitor_category_tree=item.get("competitor_category_tree"),
        competitor_bullet_points=item.get("competitor_bullet_points") or [],
        competitor_main_image_url=item.get("competitor_main_image_url") or "https://example.com/missing-image.jpg",
        sku_draft=item.get("sku_draft"),
        product_name_draft=item.get("product_name_draft"),
        adapter_mode=payload.adapter_mode,
        operator=payload.operator,
    )
    with get_connection(database_url) as worker_conn:
        try:
            risk_check = risk.run_risk_check(worker_conn, item["plan_id"], request)
            risk_state = risk.get_plan_risk_state(worker_conn, item["plan_id"])
            worker_conn.commit()
            return {"risk_check": risk_check, "risk_state": risk_state}
        except Exception:
            worker_conn.rollback()
            raise


def _count_buckets(items: list[dict[str, Any]]) -> dict[str, int]:
    counts = {key: 0 for key in ("pending", "passed", "review_pending", "blocked")}
    for item in items:
        bucket = item.get("risk_bucket") or "pending"
        counts[bucket] = counts.get(bucket, 0) + 1
    return counts
