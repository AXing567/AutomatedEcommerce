from __future__ import annotations

from enum import StrEnum


class ComplianceResult(StrEnum):
    PASS = "pass"
    WARNING = "warning"
    REJECT = "reject"
    UNKNOWN = "unknown"


class IPRiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    UNKNOWN = "unknown"


class RiskReviewStatus(StrEnum):
    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class PlanStatus(StrEnum):
    RISK_PASSED = "risk_passed"
    RISK_WARNING = "risk_warning"
    RISK_REJECTED = "risk_rejected"
    RISK_APPROVED = "risk_approved"
    MANUAL_REJECTED = "manual_rejected"


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    UPSTREAM_QUERY_FAILED = "UPSTREAM_QUERY_FAILED"
    RISK_CHECK_FAILED = "RISK_CHECK_FAILED"
    RISK_CHECK_REQUIRED = "RISK_CHECK_REQUIRED"
    AUTO_LISTING_BLOCKED = "AUTO_LISTING_BLOCKED"
