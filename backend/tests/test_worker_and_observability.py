"""Tests for QAOrchestratorAgent subagent traces, async job queue, idempotency, retries, and recovery."""

from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password
from app.models.configuration import CriteriaItem, CriteriaSet, PromptVersion
from app.models.conversation import Conversation, ConversationTurn
from app.models.enums import ConfigStatus, JobStatus, UserRole
from app.models.evaluation import EvaluationJob
from app.models.tenancy import Organization, User
from app.services.knowledge import ingest_knowledge_document
from app.worker import process_one_job


async def _seed_worker_env(db: AsyncSession) -> dict:
    org = Organization(name="Aurelia Digital Bank", slug="aurelia-worker-test")
    db.add(org)
    await db.flush()

    qm = User(
        organization_id=org.id,
        email="qm@aurelia-worker.com",
        full_name="Aurelia QM",
        role=UserRole.QUALITY_MANAGER.value,
        password_hash=hash_password("Pass1234!"),
    )
    agent = User(
        organization_id=org.id,
        email="agent@aurelia-worker.com",
        full_name="Maya Patel",
        role=UserRole.SUPPORT_AGENT.value,
        password_hash=hash_password("Pass1234!"),
    )
    db.add_all([qm, agent])
    await db.flush()

    await ingest_knowledge_document(
        db,
        organization_id=org.id,
        doc_code="AUR-REF-001",
        title="Overdraft Fee Reversal Guidelines",
        category="refund_guideline",
        version="2.1",
        content="Tier-1 agents may approve one $35.00 courtesy overdraft waiver per 12 months.",
    )

    cs = CriteriaSet(
        organization_id=org.id,
        name="Worker Rubric",
        version_number=1,
        status=ConfigStatus.PUBLISHED.value,
        pass_threshold=75.0,
    )
    cs.items.append(
        CriteriaItem(
            key="policy_compliance",
            name="Policy Compliance",
            description="Follows bank rules.",
            weight=1.0,
            pass_threshold=75.0,
            is_mandatory_compliance=True,
            sort_order=0,
        )
    )
    pv = PromptVersion(
        organization_id=org.id,
        name="Worker Prompt",
        version_number=1,
        status=ConfigStatus.PUBLISHED.value,
        system_prompt="Audit banking conversation.",
        rubric_template="Score compliance.",
        model_preference="gemini-2.5-flash",
    )

    c1 = Conversation(
        organization_id=org.id,
        external_id="WRK-01",
        channel="chat",
        source_format="json",
        subject="Overdraft inquiry",
        assigned_agent_id=agent.id,
        assigned_agent_name=agent.full_name,
    )
    c1.turns.extend(
        [
            ConversationTurn(
                organization_id=org.id,
                turn_index=0,
                speaker_role="customer",
                speaker_name="Customer",
                text="Can you waive my $35 overdraft fee?",
            ),
            ConversationTurn(
                organization_id=org.id,
                turn_index=1,
                speaker_role="agent",
                speaker_name="Maya Patel",
                text="Yes, I can approve a one-time $35 courtesy overdraft waiver for you.",
            ),
        ]
    )

    c2 = Conversation(
        organization_id=org.id,
        external_id="WRK-02",
        channel="email",
        source_format="json",
        subject="Simulated provider failure",
        assigned_agent_id=agent.id,
        assigned_agent_name=agent.full_name,
    )
    c2.turns.append(
        ConversationTurn(
            organization_id=org.id,
            turn_index=0,
            speaker_role="agent",
            speaker_name="Maya Patel",
            text="[SIMULATE_PROVIDER_FAILURE] Testing outage retry and dead-letter.",
        )
    )

    db.add_all([cs, pv, c1, c2])
    await db.commit()

    hdr = {"Authorization": f"Bearer {create_access_token(qm.id, qm.role, org.id, qm.email)}"}
    agent_hdr = {
        "Authorization": f"Bearer {create_access_token(agent.id, agent.role, org.id, agent.email)}"
    }
    return {"org": org, "qm_hdr": hdr, "agent_hdr": agent_hdr, "c1": c1, "c2": c2, "cs": cs, "pv": pv}


async def test_idempotency_batch_cancel_and_observability_subagents(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await _seed_worker_env(db_session)

    # 1. Enqueue c1 twice -> second call prevents duplicate
    r1 = await client.post(
        "/api/v1/jobs/evaluate",
        headers=env["qm_hdr"],
        json={"conversation_id": env["c1"].id},
    )
    assert r1.status_code == 201
    assert r1.json()["duplicate_prevented"] is False

    r2 = await client.post(
        "/api/v1/jobs/evaluate",
        headers=env["qm_hdr"],
        json={"conversation_id": env["c1"].id},
    )
    assert r2.status_code == 201
    assert r2.json()["duplicate_prevented"] is True
    assert r2.json()["id"] == r1.json()["id"]

    # 2. Drain queue via worker -> completes job + records all 4 subagent stages + scorer
    processed = await process_one_job(db_session, "test-worker-1")
    assert processed is not None
    assert processed.status == JobStatus.COMPLETED.value

    obs = await client.get("/api/v1/observability/executions", headers=env["qm_hdr"])
    assert obs.status_code == 200
    assert len(obs.json()) >= 1
    stages = [s["agent"] for s in obs.json()[0]["stage_logs"]]
    assert stages == [
        "IntakeGuardAgent",
        "ClaimExtractorAgent",
        "KBRetrieverAgent",
        "ComplianceJudgeAgent",
        "DeterministicScorer",
    ]

    # Support Agent cannot view Observability
    assert (
        await client.get("/api/v1/observability/executions", headers=env["agent_hdr"])
    ).status_code == 403

    # 3. Enqueue c2 with force_rerun in a batch and cancel before worker picks it up
    batch_res = await client.post(
        "/api/v1/jobs/batch",
        headers=env["qm_hdr"],
        json={
            "name": "Cancel Test Batch",
            "conversation_ids": [env["c1"].id],
            "force_rerun": True,
        },
    )
    assert batch_res.status_code == 201
    job_id = batch_res.json()["jobs"][0]["id"]
    batch_id = batch_res.json()["id"]

    cancel_res = await client.post(f"/api/v1/jobs/{job_id}/cancel", headers=env["qm_hdr"])
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    batch_detail = await client.get(f"/api/v1/batches/{batch_id}", headers=env["qm_hdr"])
    assert batch_detail.status_code == 200
    assert batch_detail.json()["cancelled_jobs"] == 1


async def test_retry_dead_letter_manual_retry_and_stalled_recovery(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await _seed_worker_env(db_session)

    # Enqueue failing job c2
    res = await client.post(
        "/api/v1/jobs/evaluate",
        headers=env["qm_hdr"],
        json={"conversation_id": env["c2"].id},
    )
    assert res.status_code == 201
    job_id = res.json()["id"]

    # Simulate 3 failed attempts -> dead_letter
    for _ in range(3):
        job_obj = (
            await db_session.execute(select(EvaluationJob).where(EvaluationJob.id == job_id))
        ).scalar_one()
        job_obj.next_run_at = datetime.now(UTC) - timedelta(seconds=5)
        await db_session.commit()
        done = await process_one_job(db_session, "test-worker-retry")
        assert done is not None

    final_job = (
        await db_session.execute(select(EvaluationJob).where(EvaluationJob.id == job_id))
    ).scalar_one()
    assert final_job.status == JobStatus.DEAD_LETTER.value
    assert final_job.attempts == 3

    # Manual retry re-queues dead_letter job
    retry_res = await client.post(f"/api/v1/jobs/{job_id}/retry", headers=env["qm_hdr"])
    assert retry_res.status_code == 200
    assert retry_res.json()["status"] == "queued"
    assert retry_res.json()["attempts"] == 0

    # Simulate stalled worker lock -> recover_stalled resets to queued
    job_obj = (
        await db_session.execute(select(EvaluationJob).where(EvaluationJob.id == job_id))
    ).scalar_one()
    job_obj.status = JobStatus.RUNNING.value
    job_obj.attempts = 1
    job_obj.locked_by = "crashed-worker"
    job_obj.heartbeat_at = datetime.now(UTC) - timedelta(minutes=10)
    await db_session.commit()

    rec_res = await client.post("/api/v1/jobs/recover-stalled", headers=env["qm_hdr"])
    assert rec_res.status_code == 200
    assert rec_res.json()["recovered_jobs"] == 1

    recovered_job = (
        await db_session.execute(select(EvaluationJob).where(EvaluationJob.id == job_id))
    ).scalar_one()
    assert recovered_job.status == JobStatus.QUEUED.value
