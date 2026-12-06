"""Async DB-backed background worker (`python -m app.worker`)."""

import argparse
import asyncio
import logging
import socket
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal, Base, engine, ensure_postgres_extensions
from app.models.enums import JobStatus
from app.models.evaluation import EvaluationJob
from app.services.evaluation_orchestrator import run_conversation_evaluation
from app.services.job_queue import claim_next_job, recover_stalled_jobs, sync_batch_status

logger = logging.getLogger("veridesk.worker")


async def process_one_job(
    db: AsyncSession, worker_id: str, organization_id: str | None = None
) -> EvaluationJob | None:
    """Claim and execute a single queued job with retry backoff & cancellation safety."""
    job = await claim_next_job(db, worker_id, organization_id=organization_id)
    if not job:
        return None
    job_id = job.id

    # Re-check cancellation flag before invoking LLM
    await db.refresh(job)
    if job.cancel_requested:
        job.status = JobStatus.CANCELLED.value
        job.locked_by = None
        job.completed_at = datetime.now(UTC)
        await db.commit()
        if job.batch_id:
            await sync_batch_status(db, job.batch_id)
        return job

    try:
        evaluation, _execution = await run_conversation_evaluation(
            db,
            organization_id=job.organization_id,
            conversation_id=job.conversation_id,
            prompt_version_id=job.prompt_version_id,
            criteria_set_id=job.criteria_set_id,
            model_name=job.model_name,
            job_id=job_id,
        )

        # Honor late cancel request before finalizing
        refreshed = (
            await db.execute(select(EvaluationJob).where(EvaluationJob.id == job_id))
        ).scalar_one()
        if refreshed.cancel_requested:
            refreshed.status = JobStatus.CANCELLED.value
        else:
            refreshed.status = JobStatus.COMPLETED.value
            refreshed.evaluation_id = evaluation.id
        refreshed.locked_by = None
        refreshed.completed_at = datetime.now(UTC)
        await db.commit()
        if refreshed.batch_id:
            await sync_batch_status(db, refreshed.batch_id)
        return refreshed

    except Exception as exc:
        await db.rollback()
        refreshed = (
            await db.execute(select(EvaluationJob).where(EvaluationJob.id == job_id))
        ).scalar_one_or_none()
        if not refreshed:
            return None
        refreshed.locked_by = None
        refreshed.error_message = str(exc)

        if refreshed.attempts < refreshed.max_attempts:
            backoff_sec = min(60, 2**refreshed.attempts)
            refreshed.status = JobStatus.QUEUED.value
            refreshed.next_run_at = datetime.now(UTC) + timedelta(seconds=backoff_sec)
        else:
            refreshed.status = JobStatus.DEAD_LETTER.value
            refreshed.completed_at = datetime.now(UTC)

        await db.commit()
        if refreshed.batch_id:
            await sync_batch_status(db, refreshed.batch_id)
        return refreshed


async def run_worker_loop(once: bool = False) -> None:
    """Continuously recover stalled jobs and process queued evaluation jobs."""
    settings = get_settings()
    await ensure_postgres_extensions(engine)
    if settings.is_sqlite:
        import app.models  # noqa: F401

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    worker_id = f"{socket.gethostname()}-{uuid.uuid4().hex[:6]}"
    logger.info("VeriDesk AI worker started: %s", worker_id)

    while True:
        async with AsyncSessionLocal() as db:
            await recover_stalled_jobs(db)
            processed = await process_one_job(db, worker_id)

        if once:
            if not processed:
                break
            continue

        if not processed:
            await asyncio.sleep(settings.WORKER_POLL_INTERVAL_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="VeriDesk AI Async Evaluation Worker")
    parser.add_argument("--once", action="store_true", help="Drain current queue and exit.")
    args = parser.parse_args()
    asyncio.run(run_worker_loop(once=args.once))


if __name__ == "__main__":
    main()
