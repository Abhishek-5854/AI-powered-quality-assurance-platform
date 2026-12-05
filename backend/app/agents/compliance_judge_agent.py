"""Subagent 4: Structured LLM-as-a-Judge verifying claims and scoring rubric criteria."""

import time

from app.agents.base import AgentResult
from app.services.llm_provider import JudgeEvaluationPayload, LLMCallMeta, LLMProvider


class ComplianceJudgeAgent:
    """Evaluates conversation criteria and claim compliance strictly against KB chunks."""

    name = "ComplianceJudgeAgent"
    stage = "4_structured_llm_judge"

    def __init__(self, llm_provider: LLMProvider) -> None:
        self.llm_provider = llm_provider

    async def run(
        self,
        *,
        system_prompt: str,
        rubric_template: str,
        wrapped_transcript: str,
        turns: list[dict],
        criteria_items: list[dict],
        claims_with_evidence: list[dict],
        model_name: str,
    ) -> AgentResult[tuple[JudgeEvaluationPayload, LLMCallMeta]]:
        t0 = time.perf_counter()
        payload, meta = await self.llm_provider.judge_conversation(
            system_prompt=system_prompt,
            rubric_template=rubric_template,
            wrapped_transcript=wrapped_transcript,
            turns=turns,
            criteria_items=criteria_items,
            claims_with_evidence=claims_with_evidence,
            model_name=model_name,
        )
        duration_ms = int((time.perf_counter() - t0) * 1000)
        return AgentResult(
            agent_name=self.name,
            stage=self.stage,
            duration_ms=duration_ms,
            output=(payload, meta),
            input_tokens=meta.input_tokens,
            output_tokens=meta.output_tokens,
            details={
                "model_used": meta.model_used,
                "repair_retried": meta.repair_retried,
                "fallback_used": meta.fallback_used,
            },
        )
