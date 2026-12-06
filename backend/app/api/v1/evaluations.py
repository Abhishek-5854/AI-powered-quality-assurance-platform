"""Evaluation inspection and immutable Human Review workflow endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.deps import TenantContext, require_roles
from app.core.rbac import ALL_ROLES, HUMAN_REVIEW_ROLES
from app.models.configuration import CriteriaSet
from app.models.conversation import Conversation
from app.models.enums import ClaimVerdict, UserRole
from app.models.evaluation import Evaluation, HumanReview
from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.schemas.evaluations import (
    EvaluationClaimOut,
    EvaluationDetailOut,
    EvaluationSummaryOut,
    HumanReviewCreate,
    HumanReviewOut,
    ResolvedCitationOut,
)
from app.services.scoring import compute_deterministic_score

router = APIRouter(prefix="/evaluations", tags=["evaluations"])


def _to_summary(ev: Evaluation, conv: Conversation | None, review: HumanReview | None) -> EvaluationSummaryOut:
    return EvaluationSummaryOut(
        id=ev.id,
        organization_id=ev.organization_id,
        conversation_id=ev.conversation_id,
        conversation_external_id=conv.external_id if conv else "",
        conversation_channel=conv.channel if conv else "",
        conversation_subject=conv.subject if conv else "",
        assigned_agent_name=conv.assigned_agent_name if conv else "",
        prompt_version_id=ev.prompt_version_id,
        criteria_set_id=ev.criteria_set_id,
        provider=ev.provider,
        model_name=ev.model_name,
        overall_score=ev.overall_score,
        passed=ev.passed,
        mandatory_compliance_passed=ev.mandatory_compliance_passed,
        injection_detected=ev.injection_detected,
        triage_priority=ev.triage_priority,
        triage_reasons=ev.triage_reasons or [],
        execution_id=ev.execution_id,
        has_human_review=review is not None,
        human_decision=review.decision if review else None,
        adjusted_overall_score=review.adjusted_overall_score if review else None,
        created_at=ev.created_at,
    )


@router.get("", response_model=list[EvaluationSummaryOut])
async def list_evaluations(
    pending_review: bool | None = Query(default=None),
    triage_priority: str | None = Query(default=None),
    passed: bool | None = Query(default=None),
    channel: str | None = Query(default=None),
    model_name: str | None = Query(default=None),
    ctx: TenantContext = Depends(require_roles(*ALL_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[EvaluationSummaryOut]:
    """List production evaluations. Support Agents see only their own human-reviewed evals."""
    org_id = ctx.require_org_id()
    stmt = (
        select(Evaluation, Conversation, HumanReview)
        .join(Conversation, Conversation.id == Evaluation.conversation_id)
        .outerjoin(HumanReview, HumanReview.evaluation_id == Evaluation.id)
        .where(
            Evaluation.organization_id == org_id,
            Evaluation.is_playground.is_(False),
        )
        .order_by(Evaluation.created_at.desc())
        .limit(200)
    )
    if ctx.role == UserRole.SUPPORT_AGENT:
        stmt = stmt.where(
            Conversation.assigned_agent_id == ctx.user.id,
            HumanReview.id.is_not(None),
        )
    if pending_review is True:
        stmt = stmt.where(HumanReview.id.is_(None))
    elif pending_review is False:
        stmt = stmt.where(HumanReview.id.is_not(None))
    if triage_priority:
        stmt = stmt.where(Evaluation.triage_priority == triage_priority)
    if passed is not None:
        stmt = stmt.where(Evaluation.passed.is_(passed))
    if channel:
        stmt = stmt.where(Conversation.channel == channel)
    if model_name:
        stmt = stmt.where(Evaluation.model_name == model_name)

    rows = (await db.execute(stmt)).all()
    return [_to_summary(ev, conv, rev) for ev, conv, rev in rows]


@router.get("/{evaluation_id}", response_model=EvaluationDetailOut)
async def get_evaluation_detail(
    evaluation_id: str,
    ctx: TenantContext = Depends(require_roles(*ALL_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> EvaluationDetailOut:
    """Inspect an evaluation with claims, resolved KB citations, transcript turns, and human review."""
    org_id = ctx.require_org_id()
    ev = (
        await db.execute(
            select(Evaluation)
            .options(
                selectinload(Evaluation.claims),
                selectinload(Evaluation.human_review),
            )
            .where(
                Evaluation.id == evaluation_id,
                Evaluation.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not ev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found.")

    conv = (
        await db.execute(
            select(Conversation)
            .options(selectinload(Conversation.turns))
            .where(Conversation.id == ev.conversation_id)
        )
    ).scalar_one_or_none()

    if ctx.role == UserRole.SUPPORT_AGENT:
        if not conv or conv.assigned_agent_id != ctx.user.id or ev.human_review is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Evaluation not found.",
            )

    # Resolve cited KB chunk excerpts for the Transcript <-> Policy Citation split view
    chunk_ids: set[str] = set()
    for cl in ev.claims:
        for cid in cl.cited_chunk_ids or []:
            chunk_ids.add(cid)

    resolved_citations: list[ResolvedCitationOut] = []
    if chunk_ids:
        chunk_rows = (
            await db.execute(
                select(DocumentChunk, KnowledgeDocument)
                .join(KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id)
                .where(
                    DocumentChunk.id.in_(list(chunk_ids)),
                    DocumentChunk.organization_id == org_id,
                )
            )
        ).all()
        for chunk, doc in chunk_rows:
            resolved_citations.append(
                ResolvedCitationOut(
                    chunk_id=chunk.id,
                    document_id=doc.id,
                    doc_code=doc.doc_code,
                    doc_title=doc.title,
                    section_heading=chunk.section_heading,
                    chunk_text=chunk.chunk_text,
                )
            )

    turns_out = [
        {
            "turn_index": t.turn_index,
            "speaker_role": t.speaker_role,
            "speaker_name": t.speaker_name,
            "timestamp": t.timestamp.isoformat(),
            "text": t.text,
        }
        for t in sorted(conv.turns, key=lambda x: x.turn_index)
    ] if conv else []

    summary = _to_summary(ev, conv, ev.human_review)
    return EvaluationDetailOut(
        **summary.model_dump(),
        criteria_snapshot=ev.criteria_snapshot or [],
        criterion_results=ev.criterion_results or [],
        summary=ev.summary,
        injection_signals=ev.injection_signals or [],
        claims=[EvaluationClaimOut.model_validate(c) for c in sorted(ev.claims, key=lambda x: x.turn_index)],
        resolved_citations=resolved_citations,
        human_review=HumanReviewOut.model_validate(ev.human_review) if ev.human_review else None,
        turns=turns_out,
    )


@router.post("/{evaluation_id}/review", response_model=HumanReviewOut)
async def submit_human_review(
    evaluation_id: str,
    payload: HumanReviewCreate,
    ctx: TenantContext = Depends(require_roles(*HUMAN_REVIEW_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> HumanReviewOut:
    """Approve, reject, or override AI evaluation scores while keeping original AI results intact."""
    org_id = ctx.require_org_id()
    ev = (
        await db.execute(
            select(Evaluation)
            .options(
                selectinload(Evaluation.claims),
                selectinload(Evaluation.human_review),
            )
            .where(
                Evaluation.id == evaluation_id,
                Evaluation.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not ev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found.")

    ai_by_key = {item["criterion_key"]: item for item in (ev.criterion_results or [])}
    snapshot_items = ev.criteria_snapshot or []

    # Merge human overrides with AI scores for unchanged criteria
    merged_assessments: list[dict] = []
    disagreement_count = 0
    abs_diffs: list[float] = []

    for snap in snapshot_items:
        key = snap["key"]
        ai_score = float(ai_by_key.get(key, {}).get("score", 0.0))
        human_score = float(payload.adjusted_criterion_scores.get(key, ai_score))
        human_score = round(max(0.0, min(100.0, human_score)), 2)

        diff = abs(human_score - ai_score)
        abs_diffs.append(diff)
        threshold = float(snap.get("pass_threshold", 70.0))
        if diff >= 10.0 or ((human_score >= threshold) != (ai_score >= threshold)):
            disagreement_count += 1

        merged_assessments.append({"criterion_key": key, "score": human_score})

    if payload.decision.value == "rejected" and disagreement_count == 0:
        disagreement_count = 1

    # Recompute deterministic overall score from human-adjusted criterion scores
    claim_verdicts = [{"verdict": c.verdict} for c in ev.claims]
    # If reviewer explicitly approved with passing scores after rejecting AI false-positive flag,
    # compute deterministic math purely from human scores unless rejected
    effective_claims = (
        [{"verdict": ClaimVerdict.VERIFIED.value}]
        if payload.decision.value == "overridden" and payload.adjusted_criterion_scores
        else claim_verdicts
    )
    criteria_set = (
        await db.execute(select(CriteriaSet).where(CriteriaSet.id == ev.criteria_set_id))
    ).scalar_one_or_none()
    overall_threshold = criteria_set.pass_threshold if criteria_set else 75.0
    if snapshot_items:
        det = compute_deterministic_score(
            raw_assessments=merged_assessments,
            criteria_items=snapshot_items,
            overall_pass_threshold=overall_threshold,
            claim_verdicts=effective_claims,
        )
        adj_overall = det.overall_score
        adj_passed = (
            False if payload.decision.value == "rejected" else det.passed
        )
    else:
        adj_overall = ev.overall_score
        adj_passed = ev.passed

    mean_diff = sum(abs_diffs) / len(abs_diffs) if abs_diffs else 0.0
    agreement = round(max(0.0, 1.0 - (mean_diff / 100.0)), 4)
    if payload.decision.value == "rejected" and agreement > 0.5:
        agreement = 0.4

    final_scores_map = {a["criterion_key"]: a["score"] for a in merged_assessments}

    review = ev.human_review
    if review is None:
        review = HumanReview(
            evaluation_id=ev.id,
            organization_id=org_id,
            reviewer_id=ctx.user.id,
            decision=payload.decision.value,
            adjusted_criterion_scores=final_scores_map,
            adjusted_overall_score=adj_overall,
            adjusted_passed=adj_passed,
            feedback=payload.feedback,
            disagreement_count=disagreement_count,
            ai_agreement_score=agreement,
        )
        db.add(review)
    else:
        review.reviewer_id = ctx.user.id
        review.decision = payload.decision.value
        review.adjusted_criterion_scores = final_scores_map
        review.adjusted_overall_score = adj_overall
        review.adjusted_passed = adj_passed
        review.feedback = payload.feedback
        review.disagreement_count = disagreement_count
        review.ai_agreement_score = agreement

    await db.commit()
    await db.refresh(review)
    return HumanReviewOut.model_validate(review)
