from enum import StrEnum


class PlanStatus(StrEnum):
    AI_PASSED = "ai_passed"
    AI_REJECTED = "ai_rejected"
    AI_FAILED = "ai_failed"
    MANUAL_APPROVED = "manual_approved"
    MANUAL_REJECTED = "manual_rejected"


class EstimateTag(StrEnum):
    EXCELLENT = "excellent"
    GOOD = "good"
    BAD = "bad"


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    UPSTREAM_QUERY_FAILED = "UPSTREAM_QUERY_FAILED"
    AI_PLAN_GENERATION_FAILED = "AI_PLAN_GENERATION_FAILED"
    AI_OUTPUT_INVALID_JSON = "AI_OUTPUT_INVALID_JSON"
    AI_OUTPUT_SCHEMA_INVALID = "AI_OUTPUT_SCHEMA_INVALID"
    SKU_NAMING_INVALID = "SKU_NAMING_INVALID"
