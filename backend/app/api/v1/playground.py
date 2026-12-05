"""Model Comparison Playground endpoint (side-by-side multi-configuration comparison)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.orchestrator import QAOrchestratorAgent
from app.core.database import get_db
from app.core.deps import TenantContext, require_roles
from app.core.rbac import EVALUATION_TRIGGER_ROLES
from app.models.conversation import Conversation
from app.schemas.evaluations import (
    PlaygroundCompareRequest,
    PlaygroundCompareResponse,
    PlaygroundConfigResultOut,
)
from app.services.job_queue import resolve_eval_configs

router = APIRouter(prefix="/playground", tags=["playground"])


@router.post("/compare", response_model=PlaygroundCompareResponse)
async def compare_configurations(
    payload: PlaygroundCompareRequest,
    ctx: TenantContext = Depends(require_roles(*EVALUATION_TRIGGER_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> PlaygroundCompareResponse:
    """Evaluate the same conversation across 2+ models or prompt versions side-by-side."""
    org_id = ctx.require_org_id()
    conv = (
        await db.execute(
            select(Conversation)
            .options(selectinload(Conversation.turns))
            .where(
                Conversation.id == payload.conversation_id,
                Conversation.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    turns = [
        {
            "turn_index": t.turn_index,
            "speaker_role": t.speaker_role,
            "speaker_name": t.speaker_name,
            "text": t.text,
        }
        for t in sorted(conv.turns, key=lambda x: x.turn_index)
    ]

    orchestrator = QAOrchestratorAgent()
    results: list[PlaygroundConfigResultOut] = []

    for cfg in payload.configs:
        prompt, criteria, model_name = await resolve_eval_configs(
            db,
            organization_id=org_id,
            prompt_version_id=cfg.prompt_version_id,
            criteria_set_id=cfg.criteria_set_id,
            model_name=cfg.model_name,
        )
        # Ensure items are loaded for orchestrator
        await db.refresh(criteria, attribute_names=["items"])

        evaluation, execution, summary = await orchestrator.execute(
            db,
            organization_id=org_id,
            turns=turns,
            prompt_version=prompt,
            criteria_set=criteria,
            model_name=model_name,
            conversation_id=conv.id,
            is_playground=True,
            persist_evaluation=True,
        )
        assert evaluation is not None

        results.append(
            PlaygroundConfigResultOut(
                label=cfg.label,
                model_name=execution.model_name,
                prompt_version_id=prompt.id,
                prompt_version_number=prompt.version_number,
                criteria_set_id=criteria.id,
                execution_id=execution.id,
                overall_score=summary["overall_score"],
                passed=summary["passed"],
                mandatory_compliance_passed=summary["mandatory_compliance_passed"],
                criterion_results=summary["criterion_results"],
                claims=summary["claims"],
                summary=summary["summary"],
                latency_ms=summary["latency_ms"],
                input_tokens=summary["input_tokens"],
                output_tokens=summary["output_tokens"],
                estimated_cost_usd=summary["estimated_cost_usd"],
            )
        )

    return PlaygroundCompareResponse(conversation_id=conv.id, results=results)
