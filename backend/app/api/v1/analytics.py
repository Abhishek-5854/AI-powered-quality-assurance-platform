"""Dashboard KPIs (10 metrics) and filterable Analytics & Reporting endpoints."""

from collections import Counter, defaultdict
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.deps import TenantContext, require_roles
from app.core.rbac import ALL_ROLES, OBSERVABILITY_READ_ROLES
from app.models.conversation import Conversation
from app.models.enums import ClaimVerdict, UserRole
from app.models.evaluation import Evaluation, HumanReview
from app.models.regression import EvaluationExecution

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/dashboard", response_model=dict)
async def get_dashboard_kpis(
    ctx: TenantContext = Depends(require_roles(*ALL_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return the 10 mandatory QA, compliance, AI accuracy, and FinOps KPIs."""
    org_id = ctx.require_org_id()

    conv_stmt = select(Conversation).where(Conversation.organization_id == org_id)
    if ctx.role == UserRole.SUPPORT_AGENT:
        conv_stmt = conv_stmt.where(Conversation.assigned_agent_id == ctx.user.id)
    conversations = (await db.execute(conv_stmt)).scalars().all()
    conv_ids = {c.id for c in conversations}

    eval_stmt = (
        select(Evaluation)
        .options(selectinload(Evaluation.claims), selectinload(Evaluation.human_review))
        .where(
            Evaluation.organization_id == org_id,
            Evaluation.is_playground.is_(False),
        )
    )
    all_evals = (await db.execute(eval_stmt)).scalars().all()

    if ctx.role == UserRole.SUPPORT_AGENT:
        evals = [
            e for e in all_evals if e.conversation_id in conv_ids and e.human_review is not None
        ]
    else:
        evals = all_evals

    evaluated_conv_ids = {e.conversation_id for e in evals}
    human_reviewed = [e for e in evals if e.human_review is not None]
    pending_reviews = len(evals) - len(human_reviewed)

    avg_score = round(sum(e.overall_score for e in evals) / len(evals), 2) if evals else 0.0
    violations = sum(
        1
        for e in evals
        if (not e.mandatory_compliance_passed)
        or any(
            c.verdict in {ClaimVerdict.POLICY_VIOLATION.value, ClaimVerdict.CONTRADICTORY.value}
            for c in e.claims
        )
    )

    if human_reviewed:
        approved_cnt = sum(1 for e in human_reviewed if e.human_review.decision == "approved")
        mean_agree = sum(e.human_review.ai_agreement_score for e in human_reviewed) / len(
            human_reviewed
        )
        pass_agree = sum(
            1
            for e in human_reviewed
            if (
                e.human_review.adjusted_passed
                if e.human_review.adjusted_passed is not None
                else e.passed
            )
            == e.passed
        ) / len(human_reviewed)
    else:
        approved_cnt = 0
        mean_agree = 1.0
        pass_agree = 1.0

    if ctx.role == UserRole.SUPPORT_AGENT:
        execs = []
    else:
        execs = (
            await db.execute(
                select(EvaluationExecution).where(
                    EvaluationExecution.organization_id == org_id,
                    EvaluationExecution.status == "success",
                )
            )
        ).scalars().all()

    in_tokens = sum(ex.input_tokens for ex in execs)
    out_tokens = sum(ex.output_tokens for ex in execs)
    total_cost = round(sum(ex.estimated_cost_usd for ex in execs), 6)
    avg_latency = round(sum(ex.latency_ms for ex in execs) / len(execs), 1) if execs else 0.0

    return {
        "organization_id": org_id,
        "total_conversations": len(conversations),
        "evaluated_conversations": len(evaluated_conv_ids),
        "pending_reviews": pending_reviews,
        "average_quality_score": avg_score,
        "potential_policy_violations": violations,
        "human_reviewed_evaluations": len(human_reviewed),
        "ai_accuracy_metrics": {
            "approval_rate": round(approved_cnt / len(human_reviewed), 4) if human_reviewed else 1.0,
            "mean_agreement_score": round(mean_agree, 4),
            "pass_fail_agreement_rate": round(pass_agree, 4),
        },
        "token_consumption": {
            "input_tokens": in_tokens,
            "output_tokens": out_tokens,
            "total_tokens": in_tokens + out_tokens,
        },
        "estimated_ai_costs_usd": total_cost,
        "average_evaluation_latency_ms": avg_latency,
    }


@router.get("/reports", response_model=dict)
async def get_analytics_reports(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    channel: str | None = Query(default=None),
    criterion_key: str | None = Query(default=None),
    model_name: str | None = Query(default=None),
    ctx: TenantContext = Depends(require_roles(*OBSERVABILITY_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Filterable analytics across quality trends, complaints, compliance, disagreement, cost, and models."""
    org_id = ctx.require_org_id()

    stmt = (
        select(Evaluation, Conversation, HumanReview, EvaluationExecution)
        .join(Conversation, Conversation.id == Evaluation.conversation_id)
        .outerjoin(HumanReview, HumanReview.evaluation_id == Evaluation.id)
        .outerjoin(EvaluationExecution, EvaluationExecution.id == Evaluation.execution_id)
        .options(selectinload(Evaluation.claims))
        .where(
            Evaluation.organization_id == org_id,
            Evaluation.is_playground.is_(False),
        )
        .order_by(Evaluation.created_at.asc())
    )
    if date_from:
        stmt = stmt.where(Evaluation.created_at >= date_from)
    if date_to:
        stmt = stmt.where(Evaluation.created_at <= date_to)
    if channel:
        stmt = stmt.where(Conversation.channel == channel)
    if model_name:
        stmt = stmt.where(Evaluation.model_name == model_name)

    rows = (await db.execute(stmt)).all()

    trend_buckets: dict[str, list[tuple[float, bool]]] = defaultdict(list)
    complaint_buckets: dict[str, list[float]] = defaultdict(list)
    compliance_counts: Counter[str] = Counter()
    disagreement_by_criterion: dict[str, list[float]] = defaultdict(list)
    cost_buckets: dict[str, dict] = defaultdict(lambda: {"cost_usd": 0.0, "tokens": 0, "runs": 0})
    model_buckets: dict[str, list[dict]] = defaultdict(list)

    for ev, conv, rev, ex in rows:
        day_key = (conv.started_at or ev.created_at).strftime("%Y-%m-%d")

        effective_score = ev.overall_score
        if criterion_key:
            matched = [
                cr for cr in (ev.criterion_results or []) if cr.get("criterion_key") == criterion_key
            ]
            if not matched:
                continue
            effective_score = float(matched[0].get("score", ev.overall_score))

        trend_buckets[day_key].append((effective_score, ev.passed))
        topic = (conv.subject or "General Support").split("—")[0].split(":")[0].strip()
        complaint_buckets[topic].append(effective_score)

        for cl in ev.claims:
            if cl.verdict != ClaimVerdict.VERIFIED.value:
                compliance_counts[cl.verdict] += 1
        if ev.injection_detected:
            compliance_counts["PROMPT_INJECTION"] += 1

        if rev is not None:
            ai_map = {cr["criterion_key"]: float(cr["score"]) for cr in (ev.criterion_results or [])}
            for c_key, human_val in (rev.adjusted_criterion_scores or {}).items():
                if criterion_key and c_key != criterion_key:
                    continue
                if c_key in ai_map:
                    disagreement_by_criterion[c_key].append(abs(float(human_val) - ai_map[c_key]))

        tokens = (ex.input_tokens + ex.output_tokens) if ex else 0
        cost = ex.estimated_cost_usd if ex else 0.0
        latency = ex.latency_ms if ex else 0

        cost_buckets[day_key]["cost_usd"] += cost
        cost_buckets[day_key]["tokens"] += tokens
        cost_buckets[day_key]["runs"] += 1

        model_buckets[ev.model_name].append(
            {
                "score": effective_score,
                "passed": ev.passed,
                "latency_ms": latency,
                "tokens": tokens,
                "cost_usd": cost,
            }
        )

    quality_trends = [
        {
            "date": day,
            "avg_score": round(sum(s for s, _ in vals) / len(vals), 2),
            "pass_rate": round(sum(1 for _, p in vals if p) / len(vals), 4),
            "evaluations": len(vals),
        }
        for day, vals in sorted(trend_buckets.items())
    ]

    recurring_complaints = sorted(
        [
            {
                "topic": topic,
                "count": len(scores),
                "avg_score": round(sum(scores) / len(scores), 2),
            }
            for topic, scores in complaint_buckets.items()
        ],
        key=lambda x: x["count"],
        reverse=True,
    )[:10]

    common_compliance_issues = [
        {"issue_type": k, "count": v}
        for k, v in compliance_counts.most_common()
    ]

    human_review_disagreement = [
        {
            "criterion_key": c_key,
            "reviewed_count": len(diffs),
            "avg_score_delta": round(sum(diffs) / len(diffs), 2),
            "major_disagreements": sum(1 for d in diffs if d >= 10.0),
        }
        for c_key, diffs in sorted(disagreement_by_criterion.items())
    ]

    ai_evaluation_costs = [
        {
            "date": day,
            "cost_usd": round(vals["cost_usd"], 6),
            "tokens": vals["tokens"],
            "runs": vals["runs"],
        }
        for day, vals in sorted(cost_buckets.items())
    ]

    model_performance = [
        {
            "model_name": m_name,
            "evaluations": len(items),
            "avg_score": round(sum(i["score"] for i in items) / len(items), 2),
            "pass_rate": round(sum(1 for i in items if i["passed"]) / len(items), 4),
            "avg_latency_ms": round(sum(i["latency_ms"] for i in items) / len(items), 1),
            "total_cost_usd": round(sum(i["cost_usd"] for i in items), 6),
            "total_tokens": sum(i["tokens"] for i in items),
        }
        for m_name, items in sorted(model_buckets.items())
    ]

    return {
        "filters": {
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
            "channel": channel,
            "criterion_key": criterion_key,
            "model_name": model_name,
        },
        "quality_trends": quality_trends,
        "recurring_complaints": recurring_complaints,
        "common_compliance_issues": common_compliance_issues,
        "human_review_disagreement": human_review_disagreement,
        "ai_evaluation_costs": ai_evaluation_costs,
        "model_performance": model_performance,
    }
