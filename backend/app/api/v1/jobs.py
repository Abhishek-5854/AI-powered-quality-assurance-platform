"""Async evaluation job queue, batch evaluation, cancellation, retry, and recovery endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import TenantContext, require_roles
from app.core.rbac import EVALUATION_TRIGGER_ROLES, REGRESSION_MANAGE_ROLES
from app.models.enums import JobStatus
from app.models.evaluation import EvaluationBatch, EvaluationJob
from app.schemas.jobs import (
    BatchEvalJobRequest,
    EvaluationBatchOut,
    EvaluationJobOut,
    SingleEvalJobRequest,
)
from app.services.evaluation_orchestrator import run_conversation_evaluation
from app.services.job_queue import (
    enqueue_batch_jobs,
    enqueue_single_job,
    recover_stalled_jobs,
    resolve_eval_configs,
    sync_batch_status,
)
from app.worker import process_one_job

router = APIRouter(tags=["async-jobs"])


@router.post("/jobs/evaluate", response_model=EvaluationJobOut, status_code=status.HTTP_201_CREATED)
async def enqueue_evaluation(
    payload: SingleEvalJobRequest,
    ctx: TenantContext = Depends(require_roles(*EVALUATION_TRIGGER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> EvaluationJobOut:
    """Enqueue an async evaluation job with idempotency-based duplicate prevention."""
    org_id = ctx.require_org_id()
    prompt, criteria, model_name = await resolve_eval_configs(
        db,
        organization_id=org_id,
        prompt_version_id=payload.prompt_version_id,
        criteria_set_id=payload.criteria_set_id,
        model_name=payload.model_name,
    )
    job, duplicate = await enqueue_single_job(
        db,
        organization_id=org_id,
        conversation_id=payload.conversation_id,
        prompt_version_id=prompt.id,
        criteria_set_id=criteria.id,
        model_name=model_name,
        created_by=ctx.user.id,
        idempotency_key=payload.idempotency_key,
        force_rerun=payload.force_rerun,
    )
    out = EvaluationJobOut.model_validate(job)
    out.duplicate_prevented = duplicate
    return out


@router.post("/jobs/evaluate-sync", response_model=dict)
async def evaluate_conversation_sync(
    payload: SingleEvalJobRequest,
    ctx: TenantContext = Depends(require_roles(*EVALUATION_TRIGGER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Run QAOrchestratorAgent immediately for interactive single-conversation audits."""
    org_id = ctx.require_org_id()
    prompt, criteria, model_name = await resolve_eval_configs(
        db,
        organization_id=org_id,
        prompt_version_id=payload.prompt_version_id,
        criteria_set_id=payload.criteria_set_id,
        model_name=payload.model_name,
    )
    evaluation, execution = await run_conversation_evaluation(
        db,
        organization_id=org_id,
        conversation_id=payload.conversation_id,
        prompt_version_id=prompt.id,
        criteria_set_id=criteria.id,
        model_name=model_name,
    )
    return {
        "evaluation_id": evaluation.id,
        "execution_id": execution.id,
        "trace_id": execution.trace_id,
        "overall_score": evaluation.overall_score,
        "passed": evaluation.passed,
        "mandatory_compliance_passed": evaluation.mandatory_compliance_passed,
        "triage_priority": evaluation.triage_priority,
        "injection_detected": evaluation.injection_detected,
        "model_name": evaluation.model_name,
        "latency_ms": execution.latency_ms,
        "estimated_cost_usd": execution.estimated_cost_usd,
    }


@router.post("/jobs/batch", response_model=EvaluationBatchOut, status_code=status.HTTP_201_CREATED)
async def create_batch_evaluation(
    payload: BatchEvalJobRequest,
    ctx: TenantContext = Depends(require_roles(*EVALUATION_TRIGGER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> EvaluationBatchOut:
    """Enqueue a batch evaluation across multiple conversations atomically."""
    org_id = ctx.require_org_id()
    prompt, criteria, model_name = await resolve_eval_configs(
        db,
        organization_id=org_id,
        prompt_version_id=payload.prompt_version_id,
        criteria_set_id=payload.criteria_set_id,
        model_name=payload.model_name,
    )
    batch, jobs = await enqueue_batch_jobs(
        db,
        organization_id=org_id,
        name=payload.name,
        conversation_ids=payload.conversation_ids,
        prompt_version_id=prompt.id,
        criteria_set_id=criteria.id,
        model_name=model_name,
        created_by=ctx.user.id,
        force_rerun=payload.force_rerun,
    )
    out = EvaluationBatchOut.model_validate(batch)
    out.jobs = [EvaluationJobOut.model_validate(j) for j in jobs]
    return out


@router.get("/jobs", response_model=list[EvaluationJobOut])
async def list_jobs(
    status_filter: JobStatus | None = Query(default=None, alias="status"),
    ctx: TenantContext = Depends(require_roles(*EVALUATION_TRIGGER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[EvaluationJobOut]:
    """List async evaluation jobs for the active organization."""
    org_id = ctx.require_org_id()
    stmt = (
        select(EvaluationJob)
        .where(EvaluationJob.organization_id == org_id)
        .order_by(EvaluationJob.created_at.desc())
        .limit(200)
    )
    if status_filter:
        stmt = stmt.where(EvaluationJob.status == status_filter.value)
    rows = (await db.execute(stmt)).scalars().all()
    return [EvaluationJobOut.model_validate(j) for j in rows]


@router.get("/batches", response_model=list[EvaluationBatchOut])
async def list_batches(
    ctx: TenantContext = Depends(require_roles(*EVALUATION_TRIGGER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[EvaluationBatchOut]:
    """List evaluation batches for the active organization."""
    org_id = ctx.require_org_id()
    batches = (
        await db.execute(
            select(EvaluationBatch)
            .where(EvaluationBatch.organization_id == org_id)
            .order_by(EvaluationBatch.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    return [EvaluationBatchOut.model_validate(b) for b in batches]


@router.get("/batches/{batch_id}", response_model=EvaluationBatchOut)
async def get_batch_detail(
    batch_id: str,
    ctx: TenantContext = Depends(require_roles(*EVALUATION_TRIGGER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> EvaluationBatchOut:
    """Get a single batch and all its child jobs."""
    org_id = ctx.require_org_id()
    batch = (
        await db.execute(
            select(EvaluationBatch).where(
                EvaluationBatch.id == batch_id,
                EvaluationBatch.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not batch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Batch not found.")

    jobs = (
        await db.execute(
            select(EvaluationJob)
            .where(EvaluationJob.batch_id == batch.id)
            .order_by(EvaluationJob.created_at.asc())
        )
    ).scalars().all()
    out = EvaluationBatchOut.model_validate(batch)
    out.jobs = [EvaluationJobOut.model_validate(j) for j in jobs]
    return out


@router.post("/jobs/{job_id}/cancel", response_model=EvaluationJobOut)
async def cancel_job(
    job_id: str,
    ctx: TenantContext = Depends(require_roles(*EVALUATION_TRIGGER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> EvaluationJobOut:
    """Cancel a queued job immediately or signal a running job to abort."""
    org_id = ctx.require_org_id()
    job = (
        await db.execute(
            select(EvaluationJob).where(
                EvaluationJob.id == job_id,
                EvaluationJob.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    if job.status in {JobStatus.COMPLETED.value, JobStatus.CANCELLED.value}:
        return EvaluationJobOut.model_validate(job)

    job.cancel_requested = True
    if job.status == JobStatus.QUEUED.value:
        job.status = JobStatus.CANCELLED.value
        job.completed_at = datetime.now(UTC)
    await db.commit()
    if job.batch_id:
        await sync_batch_status(db, job.batch_id)
    await db.refresh(job)
    return EvaluationJobOut.model_validate(job)


@router.post("/jobs/{job_id}/retry", response_model=EvaluationJobOut)
async def retry_job(
    job_id: str,
    ctx: TenantContext = Depends(require_roles(*REGRESSION_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> EvaluationJobOut:
    """Recover a failed, dead-letter, or cancelled job back onto the queue."""
    org_id = ctx.require_org_id()
    job = (
        await db.execute(
            select(EvaluationJob).where(
                EvaluationJob.id == job_id,
                EvaluationJob.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    if job.status in {JobStatus.QUEUED.value, JobStatus.RUNNING.value}:
        return EvaluationJobOut.model_validate(job)

    job.status = JobStatus.QUEUED.value
    job.attempts = 0
    job.cancel_requested = False
    job.error_message = None
    job.locked_by = None
    job.heartbeat_at = None
    job.completed_at = None
    job.next_run_at = datetime.now(UTC)
    await db.commit()
    if job.batch_id:
        await sync_batch_status(db, job.batch_id)
    await db.refresh(job)
    return EvaluationJobOut.model_validate(job)


@router.post("/jobs/recover-stalled", response_model=dict)
async def trigger_stalled_recovery(
    ctx: TenantContext = Depends(require_roles(*REGRESSION_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Recover stalled worker jobs whose lease heartbeat expired."""
    ctx.require_org_id()
    recovered_count = await recover_stalled_jobs(db)
    return {"recovered_jobs": recovered_count}


@router.post("/jobs/drain", response_model=dict)
async def drain_queued_jobs(
    limit: int = Query(default=20, ge=1, le=100),
    ctx: TenantContext = Depends(require_roles(*REGRESSION_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Process up to `limit` queued jobs for the active organization."""
    org_id = ctx.require_org_id()
    processed_ids: list[str] = []
    for _ in range(limit):
        job = await process_one_job(db, f"api-drain-{ctx.user.id[:8]}", organization_id=org_id)
        if not job:
            break
        processed_ids.append(job.id)
    return {"processed_count": len(processed_ids), "job_ids": processed_ids}
