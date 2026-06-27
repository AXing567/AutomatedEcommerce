from enum import StrEnum


class BatchStatus(StrEnum):
    CREATED = "created"
    COLLECTING = "collecting"
    COLLECTED = "collected"
    COLLECT_FAILED = "collect_failed"
    SCREENING = "screening"
    REVIEWING = "reviewing"
    COMPLETED = "completed"
    CLOSED = "closed"


class CandidateStatus(StrEnum):
    COLLECTED = "collected"
    DATA_INCOMPLETE = "data_incomplete"
    COLLECT_FAILED = "collect_failed"
    PLAN_GENERATED = "plan_generated"
    ALL_PLANS_REJECTED = "all_plans_rejected"
    CLOSED = "closed"


class IntegrationTaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL_SUCCESS = "partial_success"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ExceptionStatus(StrEnum):
    OPEN = "open"
    PROCESSING = "processing"
    RESOLVED = "resolved"
    CLOSED = "closed"


class ExceptionLevel(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    BLOCKER = "blocker"


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    SELLER_SPRITE_AUTH_FAILED = "SELLER_SPRITE_AUTH_FAILED"
    SELLER_SPRITE_QUERY_FAILED = "SELLER_SPRITE_QUERY_FAILED"
    SELLER_SPRITE_RATE_LIMITED = "SELLER_SPRITE_RATE_LIMITED"
    CANDIDATE_REQUIRED_FIELD_MISSING = "CANDIDATE_REQUIRED_FIELD_MISSING"
