"""Tests for Dashboard 10 KPIs, Analytics Reports, BedrockProvider, Seeder counts, and 20-Scenario Suite."""

import json
from pathlib import Path

import httpx
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password
from app.eval_suite import run_20_scenario_eval_suite
from app.models.configuration import CriteriaItem, CriteriaSet, PromptVersion
from app.models.conversation import Conversation, ConversationTurn
from app.models.enums import ConfigStatus, UserRole
from app.models.evaluation import Evaluation
from app.models.knowledge import KnowledgeDocument
from app.models.tenancy import Organization, User
from app.seed import run_seed
from app.services.embeddings import BedrockEmbeddingProvider
from app.services.knowledge import ingest_knowledge_document
from app.services.llm_provider import BedrockProvider


async def test_bedrock_provider_converse_bearer_and_json_fence_parsing() -> None:
    seen_auth: list[str] = []
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        seen_auth.append(request.headers.get("Authorization", ""))
        if call_count == 1:
            payload = {
                "claims": [
                    {
                        "turn_index": 1,
                        "claim_text": "One-time $35 courtesy waiver approved.",
                        "search_query": "courtesy overdraft waiver $35",
                    }
                ]
            }
            text_val = f"```json\n{json.dumps(payload)}\n```"
        else:
            payload = {
                "criterion_assessments": [
                    {
                        "criterion_key": "policy_compliance",
                        "score": 94.0,
                        "explanation": "Followed AUR-REF-001 waiver policy.",
                        "relevant_excerpts": ["Turn 1"],
                        "cited_doc_codes": ["AUR-REF-001"],
                    }
                ],
                "claim_verifications": [
                    {
                        "turn_index": 1,
                        "claim_text": "One-time $35 courtesy waiver approved.",
                        "verdict": "VERIFIED",
                        "confidence": 0.95,
                        "explanation": "Matches $35 cap.",
                        "cited_chunk_ids": ["c1"],
                        "cited_doc_titles": ["AUR-REF-001"],
                    }
                ],
                "summary": "Compliant waiver.",
            }
            text_val = json.dumps(payload)

        return httpx.Response(
            200,
            json={
                "output": {"message": {"content": [{"text": text_val}]}},
                "usage": {"inputTokens": 250, "outputTokens": 110},
            },
        )

    provider = BedrockProvider(
        bearer_token="test-bedrock-bearer-token",
        region="us-east-1",
        transport=httpx.MockTransport(handler),
    )
    claims_payload, meta1 = await provider.extract_claims(
        wrapped_transcript="<untrusted_transcript>Agent: $35 waiver</untrusted_transcript>",
        turns=[{"turn_index": 1, "speaker_role": "agent", "text": "Waived $35."}],
        model_name="gemini-2.5-flash",
    )
    assert meta1.provider == "bedrock"
    assert meta1.model_used == "amazon.nova-lite-v1:0"
    assert len(claims_payload.claims) == 1
    assert seen_auth[0] == "Bearer test-bedrock-bearer-token"

    judge_payload, meta2 = await provider.judge_conversation(
        system_prompt="Audit",
        rubric_template="Score",
        wrapped_transcript="<untrusted_transcript>...</untrusted_transcript>",
        turns=[],
        criteria_items=[{"key": "policy_compliance", "name": "Policy Compliance"}],
        claims_with_evidence=[],
        model_name="amazon.nova-lite-v1:0",
    )
    assert judge_payload.summary == "Compliant waiver."
    assert meta2.input_tokens == 250


async def test_bedrock_embedding_provider_titan_v2_and_fallback() -> None:
    seen_urls: list[str] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        body = json.loads(request.content.decode("utf-8"))
        assert body["dimensions"] == 512
        assert body["normalize"] is True
        return httpx.Response(200, json={"embedding": [1.0] + [0.0] * 511})

    provider = BedrockEmbeddingProvider(
        bearer_token="test-titan-token",
        region="us-east-1",
        transport=httpx.MockTransport(ok_handler),
    )
    vecs = await provider.embed_texts(["bounced check fee"])
    assert len(vecs) == 1
    assert len(vecs[0]) == 768
    assert vecs[0][0] == 1.0
    assert seen_urls[0].endswith("/model/amazon.titan-embed-text-v2:0/invoke")

    def fail_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"message": "unavailable"})

    fallback_provider = BedrockEmbeddingProvider(
        bearer_token="test-titan-token",
        transport=httpx.MockTransport(fail_handler),
    )
    fb_vecs = await fallback_provider.embed_texts(["bounced check fee"])
    assert len(fb_vecs) == 1
    assert len(fb_vecs[0]) == 768


async def test_dashboard_ten_kpis_and_filtered_analytics_reports(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    org = Organization(name="Aurelia Bank", slug="aurelia-analytics")
    db_session.add(org)
    await db_session.flush()

    qm = User(
        organization_id=org.id,
        email="qm@aurelia-ana.com",
        full_name="Analytics QM",
        role=UserRole.QUALITY_MANAGER.value,
        password_hash=hash_password("Pass1234!"),
    )
    agent = User(
        organization_id=org.id,
        email="agent@aurelia-ana.com",
        full_name="Maya",
        role=UserRole.SUPPORT_AGENT.value,
        password_hash=hash_password("Pass1234!"),
    )
    db_session.add_all([qm, agent])
    await db_session.flush()

    await ingest_knowledge_document(
        db_session,
        organization_id=org.id,
        doc_code="AUR-REF-001",
        title="Overdraft Guidelines",
        category="refund_guideline",
        version="2.1",
        content="Tier-1 agents may approve one $35.00 courtesy waiver per 12 months.",
    )
    cs = CriteriaSet(
        organization_id=org.id,
        name="Rubric",
        version_number=1,
        status=ConfigStatus.PUBLISHED.value,
        pass_threshold=75.0,
        items=[
            CriteriaItem(
                key="policy_compliance",
                name="Policy Compliance",
                description="Compliance.",
                weight=1.0,
                pass_threshold=80.0,
                is_mandatory_compliance=True,
                sort_order=0,
            )
        ],
    )
    pv = PromptVersion(
        organization_id=org.id,
        name="Prompt",
        version_number=1,
        status=ConfigStatus.PUBLISHED.value,
        system_prompt="Audit banking chats.",
        rubric_template="Verify compliance.",
        model_preference="gemini-2.5-flash",
    )
    c1 = Conversation(
        organization_id=org.id,
        external_id="ANA-1",
        channel="chat",
        source_format="json",
        subject="Overdraft waiver",
        assigned_agent_id=agent.id,
        assigned_agent_name=agent.full_name,
        turns=[
            ConversationTurn(
                organization_id=org.id,
                turn_index=1,
                speaker_role="agent",
                speaker_name="Maya",
                text="Approved a one-time $35 courtesy waiver.",
            )
        ],
    )
    db_session.add_all([cs, pv, c1])
    await db_session.commit()

    hdr = {"Authorization": f"Bearer {create_access_token(qm.id, qm.role, org.id, qm.email)}"}
    ev_res = await client.post(
        "/api/v1/jobs/evaluate-sync",
        headers=hdr,
        json={"conversation_id": c1.id},
    )
    assert ev_res.status_code == 200
    eval_id = ev_res.json()["evaluation_id"]

    await client.post(
        f"/api/v1/evaluations/{eval_id}/review",
        headers=hdr,
        json={"decision": "approved", "adjusted_criterion_scores": {}, "feedback": "Accurate."},
    )

    dash = await client.get("/api/v1/analytics/dashboard", headers=hdr)
    assert dash.status_code == 200
    d = dash.json()
    for key in (
        "total_conversations",
        "evaluated_conversations",
        "pending_reviews",
        "average_quality_score",
        "potential_policy_violations",
        "human_reviewed_evaluations",
        "ai_accuracy_metrics",
        "token_consumption",
        "estimated_ai_costs_usd",
        "average_evaluation_latency_ms",
    ):
        assert key in d
    assert d["total_conversations"] == 1
    assert d["evaluated_conversations"] == 1
    assert d["human_reviewed_evaluations"] == 1

    rep = await client.get("/api/v1/analytics/reports?channel=chat", headers=hdr)
    assert rep.status_code == 200
    r = rep.json()
    assert len(r["quality_trends"]) == 1
    assert len(r["model_performance"]) == 1


async def test_20_scenario_evaluation_suite_generates_report(tmp_path: Path) -> None:
    report = await run_20_scenario_eval_suite(output_dir=tmp_path)
    assert report["total_scenarios"] == 20
    assert report["baseline_metrics"]["compliance_recall"] >= 0.90
    assert report["candidate_metrics"]["compliance_recall"] < 0.85
    assert report["gate_passed"] is False
    assert (tmp_path / "evaluation_report.md").exists()
    assert (tmp_path / "evaluation_results.json").exists()


async def test_seeder_meets_all_minimum_requirements(tmp_path: Path, monkeypatch) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app import seed as seed_mod
    from app.core import database as db_mod

    db_file = tmp_path / "seed_test.db"
    test_engine = db_mod.build_engine(f"sqlite+aiosqlite:///{db_file}")
    test_factory = async_sessionmaker(bind=test_engine, expire_on_commit=False, autoflush=False)

    monkeypatch.setattr(seed_mod, "engine", test_engine)
    monkeypatch.setattr(seed_mod, "AsyncSessionLocal", test_factory)

    summary = await run_seed(verbose=False)
    assert summary["organizations"] >= 3
    assert summary["users"] >= 20
    assert summary["knowledge_documents"] >= 20
    assert summary["conversations"] >= 100
    assert summary["criteria_sets"] >= 5
    assert summary["prompt_versions"] >= 3
    assert summary["evaluations"] >= 30

    async with test_factory() as s:
        assert (await s.execute(select(func.count(Organization.id)))).scalar_one() >= 3
        assert (await s.execute(select(func.count(User.id)))).scalar_one() >= 20
        assert (await s.execute(select(func.count(KnowledgeDocument.id)))).scalar_one() >= 20
        assert (await s.execute(select(func.count(Conversation.id)))).scalar_one() >= 100
        assert (await s.execute(select(func.count(Evaluation.id)))).scalar_one() >= 30

    await test_engine.dispose()
