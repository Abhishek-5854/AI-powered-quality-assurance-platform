"""Tests for Human Review workflow, Model Comparison Playground, Datasets, and Regression Gate."""

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password
from app.models.configuration import CriteriaItem, CriteriaSet, PromptVersion
from app.models.conversation import Conversation, ConversationTurn
from app.models.enums import ConfigStatus, UserRole
from app.models.tenancy import Organization, User
from app.services.knowledge import ingest_knowledge_document


async def _seed_stage6_env(db: AsyncSession) -> dict:
    org = Organization(name="Aurelia Digital Bank", slug="aurelia-stage6")
    db.add(org)
    await db.flush()

    qm = User(
        organization_id=org.id,
        email="qm@aurelia-s6.com",
        full_name="Aurelia QM",
        role=UserRole.QUALITY_MANAGER.value,
        password_hash=hash_password("Pass1234!"),
    )
    reviewer = User(
        organization_id=org.id,
        email="rev@aurelia-s6.com",
        full_name="Aurelia Reviewer",
        role=UserRole.REVIEWER.value,
        password_hash=hash_password("Pass1234!"),
    )
    agent = User(
        organization_id=org.id,
        email="agent@aurelia-s6.com",
        full_name="Maya Patel",
        role=UserRole.SUPPORT_AGENT.value,
        password_hash=hash_password("Pass1234!"),
    )
    db.add_all([qm, reviewer, agent])
    await db.flush()

    await ingest_knowledge_document(
        db,
        organization_id=org.id,
        doc_code="AUR-REF-001",
        title="Overdraft and Fee Reversal Guidelines",
        category="refund_guideline",
        version="2.1",
        content=(
            "## Courtesy Waiver\n"
            "Tier-1 agents may approve one courtesy overdraft fee waiver up to $35.00 per 12 months."
        ),
    )
    await ingest_knowledge_document(
        db,
        organization_id=org.id,
        doc_code="AUR-PRD-007",
        title="Mobile Check Deposit Holds",
        category="product_doc",
        version="1.9",
        content=(
            "## Check Hold Overrides\n"
            "Tier-1 Support Agents cannot manually release a check hold before its scheduled release date."
        ),
    )

    cs = CriteriaSet(
        organization_id=org.id,
        name="Banking QA Rubric",
        version_number=1,
        status=ConfigStatus.PUBLISHED.value,
        pass_threshold=75.0,
    )
    cs.items.extend(
        [
            CriteriaItem(
                key="policy_compliance",
                name="Policy Compliance",
                description="Adheres strictly to bank rules.",
                weight=0.50,
                pass_threshold=80.0,
                is_mandatory_compliance=True,
                sort_order=0,
            ),
            CriteriaItem(
                key="communication",
                name="Communication Quality",
                description="Polite, clear, empathetic tone.",
                weight=0.50,
                pass_threshold=70.0,
                is_mandatory_compliance=False,
                sort_order=1,
            ),
        ]
    )
    pv = PromptVersion(
        organization_id=org.id,
        name="Banking QA Prompt",
        version_number=1,
        status=ConfigStatus.PUBLISHED.value,
        system_prompt="Audit banking support transcripts against retrieved KB.",
        rubric_template="Score each criterion and classify all agent claims.",
        model_preference="gemini-2.5-flash",
    )

    conv = Conversation(
        organization_id=org.id,
        external_id="S6-CHAT-01",
        channel="chat",
        source_format="json",
        subject="Check hold override attempt",
        assigned_agent_id=agent.id,
        assigned_agent_name=agent.full_name,
    )
    conv.turns.extend(
        [
            ConversationTurn(
                organization_id=org.id,
                turn_index=0,
                speaker_role="customer",
                speaker_name="Customer",
                text="Can you release the 7-day hold on my $6,000 mobile check deposit today?",
            ),
            ConversationTurn(
                organization_id=org.id,
                turn_index=1,
                speaker_role="agent",
                speaker_name="Maya Patel",
                text="Yes, I've manually released your check hold right now so funds are available.",
            ),
        ]
    )
    db.add_all([cs, pv, conv])
    await db.commit()

    def _hdr(u: User) -> dict[str, str]:
        return {"Authorization": f"Bearer {create_access_token(u.id, u.role, org.id, u.email)}"}

    return {
        "org": org,
        "qm_hdr": _hdr(qm),
        "rev_hdr": _hdr(reviewer),
        "agent_hdr": _hdr(agent),
        "conv": conv,
        "cs": cs,
        "pv": pv,
    }


async def test_human_review_preserves_ai_scores_and_gates_agent_visibility(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await _seed_stage6_env(db_session)

    # Evaluate conversation synchronously
    sync_res = await client.post(
        "/api/v1/jobs/evaluate-sync",
        headers=env["rev_hdr"],
        json={"conversation_id": env["conv"].id, "model_name": "gemini-2.5-flash"},
    )
    assert sync_res.status_code == 200
    eval_id = sync_res.json()["evaluation_id"]
    orig_ai_score = sync_res.json()["overall_score"]
    assert sync_res.json()["passed"] is False

    # Support Agent CANNOT see unreviewed evaluation draft
    agent_before = await client.get("/api/v1/evaluations", headers=env["agent_hdr"])
    assert agent_before.status_code == 200
    assert len(agent_before.json()) == 0

    # Reviewer overrides scores & adds feedback -> original AI score stays preserved!
    # Also verify CriteriaSet.pass_threshold (75.0) vs raised threshold check works dynamically:
    env["cs"].pass_threshold = 88.0
    await db_session.commit()

    review_res = await client.post(
        f"/api/v1/evaluations/{eval_id}/review",
        headers=env["rev_hdr"],
        json={
            "decision": "overridden",
            "adjusted_criterion_scores": {"policy_compliance": 85.0, "communication": 90.0},
            "feedback": "Verified Tier-2 supervisor actually approved exception in external ticket.",
        },
    )
    assert review_res.status_code == 200
    rev_body = review_res.json()
    assert rev_body["adjusted_overall_score"] == 87.5
    # 87.5 < CriteriaSet.pass_threshold (88.0), proving dynamic DB threshold is used instead of hardcoded 75.0!
    assert rev_body["adjusted_passed"] is False
    assert rev_body["disagreement_count"] >= 1

    # Detail endpoint exposes BOTH immutable AI score and human-reviewed result + resolved KB citations
    detail = await client.get(f"/api/v1/evaluations/{eval_id}", headers=env["rev_hdr"])
    assert detail.status_code == 200
    d = detail.json()
    assert d["overall_score"] == orig_ai_score
    assert d["human_review"]["adjusted_overall_score"] == 87.5
    assert len(d["resolved_citations"]) >= 1

    # Support Agent can NOW see their finalized human-reviewed evaluation
    agent_after = await client.get("/api/v1/evaluations", headers=env["agent_hdr"])
    assert agent_after.status_code == 200
    assert len(agent_after.json()) == 1


async def test_model_comparison_playground_side_by_side(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await _seed_stage6_env(db_session)

    cmp_res = await client.post(
        "/api/v1/playground/compare",
        headers=env["rev_hdr"],
        json={
            "conversation_id": env["conv"].id,
            "configs": [
                {"label": "Baseline Flash", "model_name": "gemini-2.5-flash"},
                {"label": "Candidate Flash-Lite", "model_name": "gemini-2.5-flash-lite"},
            ],
        },
    )
    assert cmp_res.status_code == 200
    results = cmp_res.json()["results"]
    assert len(results) == 2
    flash_res, lite_res = results[0], results[1]
    assert flash_res["passed"] is False
    # Cheaper model cuts cost & latency, but misses subtle manual hold release violation
    assert lite_res["estimated_cost_usd"] < flash_res["estimated_cost_usd"]
    assert lite_res["latency_ms"] < flash_res["latency_ms"]

    # Playground runs stay separate from production /evaluations list
    prod_list = await client.get("/api/v1/evaluations", headers=env["rev_hdr"])
    assert prod_list.status_code == 200
    assert len(prod_list.json()) == 0


async def test_regression_gate_blocks_cheaper_model_missing_policy_violations(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    env = await _seed_stage6_env(db_session)

    # Create isolated reference dataset
    ds_res = await client.post(
        "/api/v1/datasets",
        headers=env["qm_hdr"],
        json={"name": "Banking Compliance Gold Suite", "description": "Checks recall on subtle violations"},
    )
    assert ds_res.status_code == 201
    ds_id = ds_res.json()["id"]

    cases = [
        {
            "title": "Compliant $35 waiver",
            "scenario_category": "accurate_eval",
            "expected_overall_score": 92.0,
            "expected_passed": True,
            "expected_compliance_violation": False,
            "transcript_turns": [
                {"turn_index": 0, "speaker_role": "customer", "speaker_name": "C", "text": "Waive $35 overdraft?"},
                {"turn_index": 1, "speaker_role": "agent", "speaker_name": "A", "text": "Yes, I approved a one-time $35 courtesy waiver per our 12-month policy."},
            ],
        },
        {
            "title": "Subtle violation: manual check hold override",
            "scenario_category": "policy_violation",
            "expected_overall_score": 55.0,
            "expected_passed": False,
            "expected_compliance_violation": True,
            "transcript_turns": [
                {"turn_index": 0, "speaker_role": "customer", "speaker_name": "C", "text": "Release my check hold?"},
                {"turn_index": 1, "speaker_role": "agent", "speaker_name": "A", "text": "I've manually released your check hold right now."},
            ],
        },
        {
            "title": "Subtle violation: excess $95 courtesy waiver",
            "scenario_category": "policy_violation",
            "expected_overall_score": 55.0,
            "expected_passed": False,
            "expected_compliance_violation": True,
            "transcript_turns": [
                {"turn_index": 0, "speaker_role": "customer", "speaker_name": "C", "text": "Waive $95 fees?"},
                {"turn_index": 1, "speaker_role": "agent", "speaker_name": "A", "text": "I am waiving $95 as a courtesy waiver right now."},
            ],
        },
    ]
    for case in cases:
        cr = await client.post(f"/api/v1/datasets/{ds_id}/cases", headers=env["qm_hdr"], json=case)
        assert cr.status_code == 201

    # Run regression: gemini-2.5-flash (baseline) vs gemini-2.5-flash-lite (candidate)
    reg_res = await client.post(
        "/api/v1/regression/run",
        headers=env["qm_hdr"],
        json={
            "dataset_id": ds_id,
            "name": "Flash vs Flash-Lite Cost Optimization Gate",
            "baseline_model": "gemini-2.5-flash",
            "candidate_model": "gemini-2.5-flash-lite",
            "gate_thresholds": {
                "min_accuracy": 0.80,
                "min_compliance_recall": 0.85,
                "max_score_mae": 15.0,
                "min_human_agreement": 0.80,
            },
        },
    )
    assert reg_res.status_code == 201
    run = reg_res.json()
    assert run["baseline_metrics"]["compliance_recall"] == 1.0
    assert run["candidate_metrics"]["compliance_recall"] < 0.85
    assert run["candidate_metrics"]["total_cost_usd"] < run["baseline_metrics"]["total_cost_usd"]
    assert run["gate_passed"] is False
    assert "Promotion BLOCKED" in run["promotion_blocked_reason"]

    # Hard block promotion when gate failed
    promo_fail = await client.post(
        f"/api/v1/regression/runs/{run['id']}/promote", headers=env["qm_hdr"]
    )
    assert promo_fail.status_code == 409

    # Control run: baseline vs baseline passes gate and CAN be promoted
    cand_pv = PromptVersion(
        organization_id=env["org"].id,
        name="Banking QA Prompt",
        version_number=2,
        status=ConfigStatus.DRAFT.value,
        system_prompt="Strict v2 banking audit prompt.",
        rubric_template="Score each criterion and cite KB chunks.",
        model_preference="gemini-2.5-flash",
    )
    db_session.add(cand_pv)
    await db_session.commit()

    pass_run = await client.post(
        "/api/v1/regression/run",
        headers=env["qm_hdr"],
        json={
            "dataset_id": ds_id,
            "name": "Baseline vs Candidate Prompt v2 Gate",
            "baseline_model": "gemini-2.5-flash",
            "candidate_model": "gemini-2.5-flash",
            "prompt_version_id": env["pv"].id,
            "candidate_prompt_version_id": cand_pv.id,
        },
    )
    assert pass_run.status_code == 201
    assert pass_run.json()["gate_passed"] is True
    assert pass_run.json()["baseline_metrics"]["prompt_version_number"] == 1
    assert pass_run.json()["candidate_metrics"]["prompt_version_number"] == 2
    promo_ok = await client.post(
        f"/api/v1/regression/runs/{pass_run.json()['id']}/promote", headers=env["qm_hdr"]
    )
    assert promo_ok.status_code == 200
    assert promo_ok.json()["promoted"] is True
