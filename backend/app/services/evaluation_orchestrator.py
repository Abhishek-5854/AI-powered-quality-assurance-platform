"""Facade delegating conversation evaluation runs to QAOrchestratorAgent."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.orchestrator import QAOrchestratorAgent
from app.models.configuration import CriteriaSet, PromptVersion
from app.models.conversation import Conversation
from app.models.evaluation import Evaluation
from app.models.regression import EvaluationExecution
from app.services.llm_provider import LLMProvider


async def evaluate_turns_pipeline(
    db: AsyncSession,
    *,
    organization_id: str,
    turns: list[dict],
    prompt_version: PromptVersion,
    criteria_set: CriteriaSet,
    model_name: str,
    conversation_id: str | None = None,
    job_id: str | None = None,
    regression_run_id: str | None = None,
    is_playground: bool = False,
    persist_evaluation: bool = True,
    llm_provider: LLMProvider | None = None,
) -> tuple[Evaluation | None, EvaluationExecution, dict]:
    """Run QAOrchestratorAgent across turns and record execution trace."""
    orchestrator = QAOrchestratorAgent(llm_provider=llm_provider)
    return await orchestrator.execute(
        db,
        organization_id=organization_id,
        turns=turns,
        prompt_version=prompt_version,
        criteria_set=criteria_set,
        model_name=model_name,
        conversation_id=conversation_id,
        job_id=job_id,
        regression_run_id=regression_run_id,
        is_playground=is_playground,
        persist_evaluation=persist_evaluation,
    )


async def run_conversation_evaluation(
    db: AsyncSession,
    *,
    organization_id: str,
    conversation_id: str,
    prompt_version_id: str,
    criteria_set_id: str,
    model_name: str,
    job_id: str | None = None,
    is_playground: bool = False,
) -> tuple[Evaluation, EvaluationExecution]:
    """Load conversation, prompt, and criteria set for an org and run QAOrchestratorAgent."""
    conv = (
        await db.execute(
            select(Conversation)
            .options(selectinload(Conversation.turns))
            .where(
                Conversation.id == conversation_id,
                Conversation.organization_id == organization_id,
            )
        )
    ).scalar_one_or_none()
    if not conv:
        raise ValueError("Conversation not found in organization.")

    prompt = (
        await db.execute(
            select(PromptVersion).where(
                PromptVersion.id == prompt_version_id,
                PromptVersion.organization_id == organization_id,
            )
        )
    ).scalar_one_or_none()
    if not prompt:
        raise ValueError("Prompt version not found in organization.")

    criteria_set = (
        await db.execute(
            select(CriteriaSet)
            .options(selectinload(CriteriaSet.items))
            .where(
                CriteriaSet.id == criteria_set_id,
                CriteriaSet.organization_id == organization_id,
            )
        )
    ).scalar_one_or_none()
    if not criteria_set:
        raise ValueError("Criteria set not found in organization.")

    turns = [
        {
            "turn_index": t.turn_index,
            "speaker_role": t.speaker_role,
            "speaker_name": t.speaker_name,
            "text": t.text,
        }
        for t in sorted(conv.turns, key=lambda x: x.turn_index)
    ]

    evaluation, execution, _ = await evaluate_turns_pipeline(
        db,
        organization_id=organization_id,
        turns=turns,
        prompt_version=prompt,
        criteria_set=criteria_set,
        model_name=model_name,
        conversation_id=conv.id,
        job_id=job_id,
        is_playground=is_playground,
        persist_evaluation=True,
    )
    assert evaluation is not None
    return evaluation, execution
