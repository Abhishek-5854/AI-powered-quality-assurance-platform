"""5-Stage Explicit AI Evaluation Orchestrator with Observability & Evidence Gating."""

import time
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models.configuration import CriteriaSet, PromptVersion
from app.models.conversation import Conversation
from app.models.enums import ClaimVerdict
from app.models.evaluation import Evaluation, EvaluationClaim
from app.models.regression import EvaluationExecution
from app.services.knowledge import hybrid_search
from app.services.llm_provider import LLMProvider, LLMProviderError, get_llm_provider
from app.services.scoring import (
    compute_deterministic_score,
    compute_estimated_cost_usd,
    compute_triage_priority,
)
from app.services.security_guard import scan_and_sandbox_transcript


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
    """Run the 5-stage evaluation pipeline and record full observability telemetry."""
    settings = get_settings()
    provider = llm_provider or get_llm_provider()
    trace_id = str(uuid.uuid4())
    stage_logs: list[dict] = []
    total_start = time.perf_counter()
    total_in_tokens = 0
    total_out_tokens = 0
    active_provider_name = "mock"
    active_model_used = model_name
    fallback_used = False
    fallback_from: str | None = None

    criteria_items = [
        {
            "key": item.key,
            "name": item.name,
            "description": item.description,
            "weight": item.weight,
            "pass_threshold": item.pass_threshold,
            "is_mandatory_compliance": item.is_mandatory_compliance,
        }
        for item in sorted(criteria_set.items, key=lambda i: i.sort_order)
    ]

    try:
        # Stage 1: Sanitize & Prompt Injection Guard
        t0 = time.perf_counter()
        sanitized = scan_and_sandbox_transcript(turns)
        stage_logs.append(
            {
                "stage": "1_sanitize_and_injection_guard",
                "status": "completed",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
                "details": {
                    "turn_count": len(turns),
                    "injection_detected": sanitized.injection_detected,
                    "signal_count": len(sanitized.signals),
                },
            }
        )

        # Stage 2: Claim Extraction
        t0 = time.perf_counter()
        claims_payload, extract_meta = await provider.extract_claims(
            wrapped_transcript=sanitized.wrapped_transcript,
            turns=turns,
            model_name=model_name,
        )
        total_in_tokens += extract_meta.input_tokens
        total_out_tokens += extract_meta.output_tokens
        active_provider_name = extract_meta.provider
        stage_logs.append(
            {
                "stage": "2_claim_extraction",
                "status": "completed",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
                "details": {
                    "extracted_claims": len(claims_payload.claims),
                    "tokens": extract_meta.input_tokens + extract_meta.output_tokens,
                },
            }
        )

        # Stage 3: Tenant-Scoped Hybrid RAG Retrieval per Claim
        t0 = time.perf_counter()
        claims_with_evidence: list[dict] = []
        total_hits = 0
        for claim in claims_payload.claims:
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
        stage_logs.append(
            {
                "stage": "3_hybrid_rag_retrieval",
                "status": "completed",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
                "details": {
                    "queries_executed": len(claims_with_evidence),
                    "total_chunks_retrieved": total_hits,
                    "min_evidence_floor": settings.RAG_MIN_EVIDENCE_SCORE,
                },
            }
        )

        # Stage 4: Structured LLM Judge + Validation
        t0 = time.perf_counter()
        judge_payload, judge_meta = await provider.judge_conversation(
            system_prompt=prompt_version.system_prompt,
            rubric_template=prompt_version.rubric_template,
            wrapped_transcript=sanitized.wrapped_transcript,
            turns=turns,
            criteria_items=criteria_items,
            claims_with_evidence=claims_with_evidence,
            model_name=model_name,
        )
        total_in_tokens += judge_meta.input_tokens
        total_out_tokens += judge_meta.output_tokens
        active_provider_name = judge_meta.provider
        active_model_used = judge_meta.model_used
        fallback_used = judge_meta.fallback_used
        fallback_from = judge_meta.fallback_from_model
        stage_logs.append(
            {
                "stage": "4_structured_llm_judge",
                "status": "completed",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
                "details": {
                    "model_used": active_model_used,
                    "repair_retried": judge_meta.repair_retried,
                    "fallback_used": fallback_used,
                },
            }
        )

        # Stage 5: Deterministic Evidence Floor + Weighted Scoring
        t0 = time.perf_counter()
        normalized_claims: list[dict] = []
        evidence_by_turn = {c["turn_index"]: c["evidence_hits"] for c in claims_with_evidence}
        for cv in judge_payload.claim_verifications:
            hits = evidence_by_turn.get(cv.turn_index, [])
            top_score = float(hits[0]["confidence"]) if hits else 0.0
            verdict_val = cv.verdict.value
            explanation = cv.explanation
            # Deterministic Evidence Gate: prevent VERIFIED without sufficient retrieved KB score
            if verdict_val == ClaimVerdict.VERIFIED.value and (
                not hits or top_score < settings.RAG_MIN_EVIDENCE_SCORE
            ):
                verdict_val = ClaimVerdict.INSUFFICIENT_EVIDENCE.value
                explanation = (
                    f"Evidence Gate override: retrieved KB confidence ({top_score:.2f}) "
                    f"fell below floor ({settings.RAG_MIN_EVIDENCE_SCORE:.2f})."
                )
            normalized_claims.append(
                {
                    "turn_index": cv.turn_index,
                    "claim_text": cv.claim_text,
                    "verdict": verdict_val,
                    "confidence": cv.confidence,
                    "explanation": explanation,
                    "cited_chunk_ids": cv.cited_chunk_ids,
                    "cited_doc_titles": cv.cited_doc_titles,
                    "evidence_score": round(top_score, 4),
                }
            )

        det_score = compute_deterministic_score(
            raw_assessments=[a.model_dump() for a in judge_payload.criterion_assessments],
            criteria_items=criteria_items,
            overall_pass_threshold=criteria_set.pass_threshold,
            claim_verdicts=normalized_claims,
        )
        triage_priority, triage_reasons = compute_triage_priority(
            overall_score=det_score.overall_score,
            pass_threshold=criteria_set.pass_threshold,
            passed=det_score.passed,
            mandatory_compliance_passed=det_score.mandatory_compliance_passed,
            claim_verdicts=normalized_claims,
            injection_detected=sanitized.injection_detected,
        )
        stage_logs.append(
            {
                "stage": "5_deterministic_scoring",
                "status": "completed",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
                "details": {
                    "overall_score": det_score.overall_score,
                    "passed": det_score.passed,
                    "mandatory_compliance_passed": det_score.mandatory_compliance_passed,
                    "triage_priority": triage_priority,
                },
            }
        )

        # Simulate realistic latency difference on mock runs so model comparison charts are meaningful
        elapsed_ms = int((time.perf_counter() - total_start) * 1000)
        if active_provider_name == "mock":
            elapsed_ms = max(elapsed_ms, 340 if "lite" in active_model_used.lower() else 890)
        est_cost = compute_estimated_cost_usd(active_model_used, total_in_tokens, total_out_tokens)

        execution = EvaluationExecution(
            organization_id=organization_id,
            regression_run_id=regression_run_id,
            trace_id=trace_id,
            provider=active_provider_name,
            model_name=active_model_used,
            prompt_version_id=prompt_version.id,
            status="success",
            latency_ms=elapsed_ms,
            input_tokens=total_in_tokens,
            output_tokens=total_out_tokens,
            estimated_cost_usd=est_cost,
            fallback_used=fallback_used,
            fallback_from_model=fallback_from,
            stage_logs=stage_logs,
        )
        db.add(execution)
        await db.flush()

        evaluation: Evaluation | None = None
        if persist_evaluation and conversation_id is not None:
            evaluation = Evaluation(
                organization_id=organization_id,
                conversation_id=conversation_id,
                job_id=job_id,
                prompt_version_id=prompt_version.id,
                criteria_set_id=criteria_set.id,
                criteria_snapshot=det_score.criteria_snapshot,
                provider=active_provider_name,
                model_name=active_model_used,
                overall_score=det_score.overall_score,
                passed=det_score.passed,
                mandatory_compliance_passed=det_score.mandatory_compliance_passed,
                criterion_results=det_score.criterion_results,
                summary=judge_payload.summary,
                injection_detected=sanitized.injection_detected,
                injection_signals=sanitized.signals,
                triage_priority=triage_priority,
                triage_reasons=triage_reasons,
                is_playground=is_playground,
                execution_id=execution.id,
            )
            db.add(evaluation)
            await db.flush()

            for c in normalized_claims:
                db.add(
                    EvaluationClaim(
                        evaluation_id=evaluation.id,
                        organization_id=organization_id,
                        turn_index=c["turn_index"],
                        claim_text=c["claim_text"],
                        verdict=c["verdict"],
                        confidence=c["confidence"],
                        explanation=c["explanation"],
                        cited_chunk_ids=c["cited_chunk_ids"],
                        cited_doc_titles=c["cited_doc_titles"],
                        evidence_score=c["evidence_score"],
                    )
                )

            execution.evaluation_id = evaluation.id
            if not is_playground:
                conv_res = await db.execute(
                    select(Conversation).where(Conversation.id == conversation_id)
                )
                conv = conv_res.scalar_one_or_none()
                if conv:
                    conv.status = "evaluated"

        await db.commit()
        if evaluation:
            await db.refresh(evaluation)
        await db.refresh(execution)

        summary_payload = {
            "overall_score": det_score.overall_score,
            "passed": det_score.passed,
            "mandatory_compliance_passed": det_score.mandatory_compliance_passed,
            "criterion_results": det_score.criterion_results,
            "claims": normalized_claims,
            "summary": judge_payload.summary,
            "injection_detected": sanitized.injection_detected,
            "injection_signals": sanitized.signals,
            "triage_priority": triage_priority,
            "triage_reasons": triage_reasons,
            "latency_ms": elapsed_ms,
            "input_tokens": total_in_tokens,
            "output_tokens": total_out_tokens,
            "estimated_cost_usd": est_cost,
        }
        return evaluation, execution, summary_payload

    except (LLMProviderError, Exception) as exc:
        elapsed_ms = int((time.perf_counter() - total_start) * 1000)
        stage_logs.append(
            {
                "stage": "pipeline_error",
                "status": "failed",
                "duration_ms": elapsed_ms,
                "details": {"error": str(exc)},
            }
        )
        failed_exec = EvaluationExecution(
            organization_id=organization_id,
            regression_run_id=regression_run_id,
            trace_id=trace_id,
            provider=active_provider_name,
            model_name=active_model_used,
            prompt_version_id=prompt_version.id,
            status="failed",
            latency_ms=elapsed_ms,
            input_tokens=total_in_tokens,
            output_tokens=total_out_tokens,
            estimated_cost_usd=compute_estimated_cost_usd(
                active_model_used, total_in_tokens, total_out_tokens
            ),
            fallback_used=fallback_used,
            fallback_from_model=fallback_from,
            stage_logs=stage_logs,
            error_detail=str(exc),
        )
        db.add(failed_exec)
        await db.commit()
        raise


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
    """Load conversation, prompt, and criteria set for an org and run the 5-stage pipeline."""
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
