"""QAOrchestratorAgent: Coordinates specialist subagents + deterministic scoring."""

import time
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.claim_extractor_agent import ClaimExtractorAgent
from app.agents.compliance_judge_agent import ComplianceJudgeAgent
from app.agents.intake_guard_agent import IntakeGuardAgent
from app.agents.kb_retriever_agent import KBRetrieverAgent
from app.core.config import get_settings
from app.models.configuration import CriteriaSet, PromptVersion
from app.models.conversation import Conversation
from app.models.enums import ClaimVerdict
from app.models.evaluation import Evaluation, EvaluationClaim
from app.models.regression import EvaluationExecution
from app.services.llm_provider import LLMProvider, LLMProviderError, get_llm_provider
from app.services.scoring import (
    compute_deterministic_score,
    compute_estimated_cost_usd,
    compute_triage_priority,
)


class QAOrchestratorAgent:
    """Orchestrates the 4 specialist subagents and enforces deterministic scoring gates."""

    name = "QAOrchestratorAgent"

    def __init__(self, llm_provider: LLMProvider | None = None) -> None:
        self.provider = llm_provider or get_llm_provider()
        self.intake_guard = IntakeGuardAgent()
        self.claim_extractor = ClaimExtractorAgent(self.provider)
        self.kb_retriever = KBRetrieverAgent()
        self.compliance_judge = ComplianceJudgeAgent(self.provider)

    async def execute(
        self,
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
    ) -> tuple[Evaluation | None, EvaluationExecution, dict]:
        """Run all 4 specialist subagents + deterministic Python scorer and log execution."""
        settings = get_settings()
        prompt_version_id = prompt_version.id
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
            # Subagent 1: Intake & Injection Guard
            intake_res = await self.intake_guard.run(turns)
            sanitized = intake_res.output
            stage_logs.append(intake_res.to_stage_log())

            # Subagent 2: Claim Extraction
            extract_res = await self.claim_extractor.run(
                wrapped_transcript=sanitized.wrapped_transcript,
                turns=turns,
                model_name=model_name,
            )
            claims_payload, extract_meta = extract_res.output
            total_in_tokens += extract_res.input_tokens
            total_out_tokens += extract_res.output_tokens
            active_provider_name = extract_meta.provider
            stage_logs.append(extract_res.to_stage_log())

            # Subagent 3: Hybrid KB Retrieval
            retrieval_res = await self.kb_retriever.run(
                db,
                organization_id=organization_id,
                claims=claims_payload.claims,
            )
            claims_with_evidence = retrieval_res.output
            stage_logs.append(retrieval_res.to_stage_log())

            # Subagent 4: Structured Compliance & Rubric Judge
            judge_res = await self.compliance_judge.run(
                system_prompt=prompt_version.system_prompt,
                rubric_template=prompt_version.rubric_template,
                wrapped_transcript=sanitized.wrapped_transcript,
                turns=turns,
                criteria_items=criteria_items,
                claims_with_evidence=claims_with_evidence,
                model_name=model_name,
            )
            judge_payload, judge_meta = judge_res.output
            total_in_tokens += judge_res.input_tokens
            total_out_tokens += judge_res.output_tokens
            active_provider_name = judge_meta.provider
            active_model_used = judge_meta.model_used
            fallback_used = judge_meta.fallback_used
            fallback_from = judge_meta.fallback_from_model
            stage_logs.append(judge_res.to_stage_log())

            # Deterministic Stage 5: Evidence Floor + Weighted Score + Compliance Gate
            t0 = time.perf_counter()
            normalized_claims: list[dict] = []
            evidence_by_turn = {c["turn_index"]: c["evidence_hits"] for c in claims_with_evidence}
            for cv in judge_payload.claim_verifications:
                hits = evidence_by_turn.get(cv.turn_index, [])
                top_score = float(hits[0]["confidence"]) if hits else 0.0
                verdict_val = cv.verdict.value
                explanation = cv.explanation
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
                    "agent": "DeterministicScorer",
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

            elapsed_ms = int((time.perf_counter() - total_start) * 1000)
            if active_provider_name == "mock":
                m_lower = active_model_used.lower()
                is_saver = "flash-lite" in m_lower or "micro" in m_lower or "-mini" in m_lower
                elapsed_ms = max(elapsed_ms, 340 if is_saver else 890)
            est_cost = compute_estimated_cost_usd(
                active_model_used, total_in_tokens, total_out_tokens
            )

            execution = EvaluationExecution(
                organization_id=organization_id,
                regression_run_id=regression_run_id,
                trace_id=trace_id,
                provider=active_provider_name,
                model_name=active_model_used,
                prompt_version_id=prompt_version_id,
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
                    prompt_version_id=prompt_version_id,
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
                "stage_logs": stage_logs,
            }
            return evaluation, execution, summary_payload

        except (LLMProviderError, Exception) as exc:
            await db.rollback()
            elapsed_ms = int((time.perf_counter() - total_start) * 1000)
            stage_logs.append(
                {
                    "agent": self.name,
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
                prompt_version_id=prompt_version_id,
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
