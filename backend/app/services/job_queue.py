"""Dual-mode DB-backed job queue with idempotency, retries, cancellation, and recovery."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.configuration import CriteriaSet, PromptVersion
from app.models.conversation import Conversation
from app.models.enums import ConfigStatus, JobStatus
from app.models.evaluation import EvaluationBatch, EvaluationJob


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def resolve_eval_configs(
    db: AsyncSession,
    *,
    organization_id: str,
    prompt_version_id: str | None,
    criteria_set_id: str | None,
    model_name: str | None,
) -> tuple[PromptVersion, CriteriaSet, str]:
    """Resolve explicit or default published prompt, criteria set, and model for an org."""
    if prompt_version_id:
        p_res = await db.execute(
            select(PromptVersion).where(
                PromptVersion.id == prompt_version_id,
                PromptVersion.organization_id == organization_id,
            )
        )
        prompt = p_res.scalar_one_or_none()
    else:
        p_res = await db.execute(
            select(PromptVersion)
            .where(
                PromptVersion.organization_id == organization_id,
                PromptVersion.status == ConfigStatus.PUBLISHED.value,
            )
            .order_by(PromptVersion.version_number.desc())
            .limit(1)
        )
        prompt = p_res.scalar_one_or_none()
    if not prompt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No published prompt version found for organization.",
        )

    if criteria_set_id:
        c_res = await db.execute(
            select(CriteriaSet).where(
                CriteriaSet.id == criteria_set_id,
                CriteriaSet.organization_id == organization_id,
            )
        )
        criteria = c_res.scalar_one_or_none()
    else:
        c_res = await db.execute(
            select(CriteriaSet)
            .where(
                CriteriaSet.organization_id == organization_id,
                CriteriaSet.status == ConfigStatus.PUBLISHED.value,
            )
            .order_by(CriteriaSet.version_number.desc())
            .limit(1)
        )
        criteria = c_res.scalar_one_or_none()
    if not criteria:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No published criteria set found for organization.",
        )

    settings = get_settings()
    if model_name:
        chosen_model = model_name
    elif settings.AI_PROVIDER_MODE.lower() == "bedrock":
        pref = prompt.model_preference or ""
        chosen_model = (
            settings.BEDROCK_BASELINE_MODEL
            if (not pref or pref.startswith("gemini-"))
            else pref
        )
    else:
        chosen_model = prompt.model_preference or settings.GEMINI_BASELINE_MODEL
    return prompt, criteria, chosen_model


async def enqueue_single_job(
    db: AsyncSession,
    *,
    organization_id: str,
    conversation_id: str,
    prompt_version_id: str,
    criteria_set_id: str,
    model_name: str,
    created_by: str | None = None,
    batch_id: str | None = None,
    idempotency_key: str | None = None,
    force_rerun: bool = False,
) -> tuple[EvaluationJob, bool]:
    """Enqueue an evaluation job with duplicate-processing prevention via idempotency_key."""
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.organization_id == organization_id,
            )
        )
    ).scalar_one_or_none()
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Conversation '{conversation_id}' not found in organization.",
        )

    base_key = idempotency_key or f"{conversation_id}:{prompt_version_id}:{criteria_set_id}:{model_name}"
    if force_rerun:
        base_key = f"{base_key}:rerun:{uuid.uuid4().hex[:8]}"

    existing = (
        await db.execute(
            select(EvaluationJob).where(
                EvaluationJob.organization_id == organization_id,
                EvaluationJob.idempotency_key == base_key,
            )
        )
    ).scalar_one_or_none()
    if existing and existing.status in {
        JobStatus.QUEUED.value,
        JobStatus.RUNNING.value,
        JobStatus.COMPLETED.value,
    }:
        return existing, True

    if existing and existing.status in {
        JobStatus.FAILED.value,
        JobStatus.CANCELLED.value,
        JobStatus.DEAD_LETTER.value,
    }:
        # Re-activate failed/cancelled job cleanly under same idempotency slot
        existing.status = JobStatus.QUEUED.value
        existing.attempts = 0
        existing.cancel_requested = False
        existing.error_message = None
        existing.locked_by = None
        existing.heartbeat_at = None
        existing.next_run_at = _utcnow()
        await db.commit()
        await db.refresh(existing)
        return existing, False

    job = EvaluationJob(
        organization_id=organization_id,
        batch_id=batch_id,
        conversation_id=conversation_id,
        prompt_version_id=prompt_version_id,
        criteria_set_id=criteria_set_id,
        model_name=model_name,
        idempotency_key=base_key[:128],
        status=JobStatus.QUEUED.value,
        created_by=created_by,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    return job, False


async def enqueue_batch_jobs(
    db: AsyncSession,
    *,
    organization_id: str,
    name: str,
    conversation_ids: list[str],
    prompt_version_id: str,
    criteria_set_id: str,
    model_name: str,
    created_by: str | None = None,
    force_rerun: bool = False,
) -> tuple[EvaluationBatch, list[EvaluationJob]]:
    """Create a batch parent and enqueue deduplicated evaluation jobs."""
    batch = EvaluationBatch(
        organization_id=organization_id,
        name=name,
        total_jobs=len(conversation_ids),
        status=JobStatus.QUEUED.value,
        created_by=created_by,
    )
    db.add(batch)
    await db.commit()
    await db.refresh(batch)

    jobs: list[EvaluationJob] = []
    for cid in conversation_ids:
        job, _dup = await enqueue_single_job(
            db,
            organization_id=organization_id,
            conversation_id=cid,
            prompt_version_id=prompt_version_id,
            criteria_set_id=criteria_set_id,
            model_name=model_name,
            created_by=created_by,
            batch_id=batch.id,
            force_rerun=force_rerun,
        )
        jobs.append(job)

    await sync_batch_status(db, batch.id)
    await db.refresh(batch)
    return batch, jobs


async def claim_next_job(
    db: AsyncSession, worker_id: str, organization_id: str | None = None
) -> EvaluationJob | None:
    """Atomically claim next queued job using SKIP LOCKED on Postgres or optimistic update on SQLite."""
    now = _utcnow()
    is_postgres = db.bind is not None and db.bind.dialect.name == "postgresql"

    if is_postgres:
        org_clause = "AND organization_id = :org_id" if organization_id else ""
        params: dict = {"now": now}
        if organization_id:
            params["org_id"] = organization_id
        row = (
            await db.execute(
                text(
                    f"""
                    SELECT id FROM evaluation_jobs
                    WHERE status = 'queued'
                      AND cancel_requested = FALSE
                      AND next_run_at <= :now
                      {org_clause}
                    ORDER BY created_at ASC
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                    """
                ),
                params,
            )
        ).first()
        if not row:
            return None
        job_id = row[0]
        await db.execute(
            update(EvaluationJob)
            .where(EvaluationJob.id == job_id)
            .values(
                status=JobStatus.RUNNING.value,
                locked_by=worker_id,
                heartbeat_at=now,
                started_at=now,
                attempts=EvaluationJob.attempts + 1,
            )
        )
        await db.commit()
        return (
            await db.execute(select(EvaluationJob).where(EvaluationJob.id == job_id))
        ).scalar_one_or_none()

    # SQLite safe polling claim via optimistic WHERE status = 'queued'
    stmt = (
        select(EvaluationJob.id)
        .where(
            EvaluationJob.status == JobStatus.QUEUED.value,
            EvaluationJob.cancel_requested.is_(False),
            EvaluationJob.next_run_at <= now,
        )
        .order_by(EvaluationJob.created_at.asc())
        .limit(5)
    )
    if organization_id:
        stmt = stmt.where(EvaluationJob.organization_id == organization_id)

    candidates = (await db.execute(stmt)).scalars().all()

    for job_id in candidates:
        res = await db.execute(
            update(EvaluationJob)
            .where(
                EvaluationJob.id == job_id,
                EvaluationJob.status == JobStatus.QUEUED.value,
            )
            .values(
                status=JobStatus.RUNNING.value,
                locked_by=worker_id,
                heartbeat_at=now,
                started_at=now,
                attempts=EvaluationJob.attempts + 1,
            )
        )
        await db.commit()
        if res.rowcount == 1:
            return (
                await db.execute(select(EvaluationJob).where(EvaluationJob.id == job_id))
            ).scalar_one_or_none()
    return None


async def recover_stalled_jobs(db: AsyncSession, lock_ttl_seconds: int | None = None) -> int:
    """Recover running jobs whose worker heartbeat expired (crash recovery)."""
    settings = get_settings()
    ttl = lock_ttl_seconds or settings.WORKER_LOCK_TTL_SECONDS
    cutoff = _utcnow() - timedelta(seconds=ttl)

    stalled = (
        await db.execute(
            select(EvaluationJob).where(
                EvaluationJob.status == JobStatus.RUNNING.value,
                EvaluationJob.heartbeat_at < cutoff,
            )
        )
    ).scalars().all()

    recovered = 0
    for job in stalled:
        if job.attempts < job.max_attempts:
            job.status = JobStatus.QUEUED.value
            job.locked_by = None
            job.heartbeat_at = None
            job.next_run_at = _utcnow()
            job.error_message = "Recovered from stalled worker heartbeat."
        else:
            job.status = JobStatus.DEAD_LETTER.value
            job.locked_by = None
            job.error_message = "Exhausted max attempts after worker stall."
            job.completed_at = _utcnow()
        recovered += 1
        if job.batch_id:
            await sync_batch_status(db, job.batch_id)

    if recovered:
        await db.commit()
    return recovered


async def sync_batch_status(db: AsyncSession, batch_id: str) -> None:
    """Recompute batch aggregate counts and status from child jobs."""
    batch = (
        await db.execute(select(EvaluationBatch).where(EvaluationBatch.id == batch_id))
    ).scalar_one_or_none()
    if not batch:
        return

    jobs = (
        await db.execute(select(EvaluationJob).where(EvaluationJob.batch_id == batch_id))
    ).scalars().all()

    batch.total_jobs = len(jobs)
    batch.completed_jobs = sum(1 for j in jobs if j.status == JobStatus.COMPLETED.value)
    batch.failed_jobs = sum(
        1 for j in jobs if j.status in {JobStatus.FAILED.value, JobStatus.DEAD_LETTER.value}
    )
    batch.cancelled_jobs = sum(1 for j in jobs if j.status == JobStatus.CANCELLED.value)

    if not jobs:
        batch.status = JobStatus.COMPLETED.value
    elif any(j.status in {JobStatus.QUEUED.value, JobStatus.RUNNING.value} for j in jobs):
        batch.status = JobStatus.RUNNING.value
    elif batch.cancelled_jobs == len(jobs):
        batch.status = JobStatus.CANCELLED.value
    elif batch.failed_jobs > 0 and batch.completed_jobs == 0:
        batch.status = JobStatus.FAILED.value
    elif batch.failed_jobs > 0:
        batch.status = "partial_failure"
    else:
        batch.status = JobStatus.COMPLETED.value

    await db.commit()
