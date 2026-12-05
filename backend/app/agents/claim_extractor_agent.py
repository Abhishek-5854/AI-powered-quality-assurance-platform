"""Subagent 2: Extracts verifiable support agent claims and retrieval queries."""

import time

from app.agents.base import AgentResult
from app.services.llm_provider import ExtractedClaimsPayload, LLMCallMeta, LLMProvider


class ClaimExtractorAgent:
    """Identifies factual, fee, timeline, and compliance claims made by the support agent."""

    name = "ClaimExtractorAgent"
    stage = "2_claim_extraction"

    def __init__(self, llm_provider: LLMProvider) -> None:
        self.llm_provider = llm_provider

    async def run(
        self,
        *,
        wrapped_transcript: str,
        turns: list[dict],
        model_name: str,
    ) -> AgentResult[tuple[ExtractedClaimsPayload, LLMCallMeta]]:
        t0 = time.perf_counter()
        payload, meta = await self.llm_provider.extract_claims(
            wrapped_transcript=wrapped_transcript,
            turns=turns,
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
                "extracted_claims": len(payload.claims),
                "tokens": meta.input_tokens + meta.output_tokens,
                "provider": meta.provider,
            },
        )
