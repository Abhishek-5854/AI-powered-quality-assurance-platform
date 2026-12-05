"""Schemas for async evaluation jobs, batches, and AI observability traces."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import JobStatus


class SingleEvalJobRequest(BaseModel):
    conversation_id: str
    prompt_version_id: str | None = None
    criteria_set_id: str | None = None
    model_name: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)
    force_rerun: bool = False


class BatchEvalJobRequest(BaseModel):
    name: str = Field(default="Batch Quality Audit", min_length=2, max_length=200)
    conversation_ids: list[str] = Field(min_length=1, max_length=500)
    prompt_version_id: str | None = None
    criteria_set_id: str | None = None
    model_name: str | None = None
    force_rerun: bool = False


class EvaluationJobOut(BaseModel):
    id: str
    organization_id: str
    batch_id: str | None
    conversation_id: str
    prompt_version_id: str
    criteria_set_id: str
    model_name: str
    idempotency_key: str
    status: JobStatus
    attempts: int
    max_attempts: int
    next_run_at: datetime
    locked_by: str | None
    cancel_requested: bool
    error_message: str | None
    evaluation_id: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    duplicate_prevented: bool = False

    model_config = {"from_attributes": True}


class EvaluationBatchOut(BaseModel):
    id: str
    organization_id: str
    name: str
    total_jobs: int
    completed_jobs: int
    failed_jobs: int
    cancelled_jobs: int
    status: str
    created_at: datetime
    jobs: list[EvaluationJobOut] = []

    model_config = {"from_attributes": True}


class ExecutionOut(BaseModel):
    id: str
    organization_id: str
    evaluation_id: str | None
    regression_run_id: str | None
    trace_id: str
    provider: str
    model_name: str
    prompt_version_id: str | None
    status: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float
    fallback_used: bool
    fallback_from_model: str | None
    stage_logs: list
    error_detail: str | None
    created_at: datetime

    model_config = {"from_attributes": True}
