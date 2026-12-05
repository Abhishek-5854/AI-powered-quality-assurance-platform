"""Subagent 3: Tenant-scoped Hybrid RAG retriever (Vector + Lexical RRF)."""

import time

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import AgentResult
from app.core.config import get_settings
from app.services.knowledge import hybrid_search
from app.services.llm_provider import ExtractedClaimSchema


class KBRetrieverAgent:
    """Retrieves strictly organization-scoped KB evidence per extracted claim."""

    name = "KBRetrieverAgent"
    stage = "3_hybrid_rag_retrieval"

    async def run(
        self,
        db: AsyncSession,
        *,
        organization_id: str,
        claims: list[ExtractedClaimSchema],
    ) -> AgentResult[list[dict]]:
        settings = get_settings()
        t0 = time.perf_counter()
        claims_with_evidence: list[dict] = []
        total_hits = 0

        for claim in claims:
            search_res = await hybrid_search(
                db,
                organization_id=organization_id,
                query=claim.search_query,
                top_k=min(4, settings.RAG_TOP_K),
            )
            hits_dicts = [h.model_dump() for h in search_res.hits]
            total_hits += len(hits_dicts)
            claims_with_evidence.append(
                {
                    "turn_index": claim.turn_index,
                    "claim_text": claim.claim_text,
                    "search_query": claim.search_query,
                    "min_evidence_score": settings.RAG_MIN_EVIDENCE_SCORE,
                    "evidence_hits": hits_dicts,
                }
            )

        duration_ms = int((time.perf_counter() - t0) * 1000)
        return AgentResult(
            agent_name=self.name,
            stage=self.stage,
            duration_ms=duration_ms,
            output=claims_with_evidence,
            details={
                "queries_executed": len(claims_with_evidence),
                "total_chunks_retrieved": total_hits,
                "min_evidence_floor": settings.RAG_MIN_EVIDENCE_SCORE,
            },
        )
