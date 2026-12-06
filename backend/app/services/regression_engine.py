"""Regression benchmarking engine and hard promotion gate evaluator."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.orchestrator import QAOrchestratorAgent
from app.models.configuration import CriteriaSet, PromptVersion
from app.models.enums import ClaimVerdict
from app.models.regression import ReferenceCase, ReferenceDataset, RegressionRun
from app.schemas.evaluations import GateThresholdsIn


def _compute_metrics(records: list[dict]) -> dict:
    n = len(records)
    if n == 0:
        return {
            "total_cases": 0,
            "accuracy": 0.0,
            "compliance_precision": 0.0,
            "compliance_recall": 0.0,
            "compliance_f1": 0.0,
            "score_mae": 0.0,
            "human_agreement": 0.0,
            "avg_latency_ms": 0.0,
            "total_cost_usd": 0.0,
            "total_tokens": 0,
        }

    pass_matches = sum(1 for r in records if r["actual_passed"] == r["expected_passed"])
    tp = sum(1 for r in records if r["expected_violation"] and r["actual_violation"])
    fp = sum(1 for r in records if not r["expected_violation"] and r["actual_violation"])
    fn = sum(1 for r in records if r["expected_violation"] and not r["actual_violation"])

    precision = tp / (tp + fp) if (tp + fp) > 0 else (1.0 if fn == 0 else 0.0)
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    mae = sum(abs(r["actual_score"] - r["expected_score"]) for r in records) / n
    agreement = max(0.0, 1.0 - (mae / 100.0))
    avg_latency = sum(r["latency_ms"] for r in records) / n
    total_cost = sum(r["cost_usd"] for r in records)
    total_tokens = sum(r["tokens"] for r in records)

    return {
        "total_cases": n,
        "accuracy": round(pass_matches / n, 4),
        "compliance_precision": round(precision, 4),
        "compliance_recall": round(recall, 4),
        "compliance_f1": round(f1, 4),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "score_mae": round(mae, 2),
        "human_agreement": round(agreement, 4),
        "avg_latency_ms": round(avg_latency, 1),
        "total_cost_usd": round(total_cost, 6),
        "total_tokens": int(total_tokens),
    }


async def execute_regression_benchmark(
    db: AsyncSession,
    *,
    organization_id: str,
    dataset: ReferenceDataset,
    cases: list[ReferenceCase],
    name: str,
    baseline_model: str,
    candidate_model: str,
    prompt_version: PromptVersion,
    candidate_prompt_version: PromptVersion | None = None,
    criteria_set: CriteriaSet,
    thresholds: GateThresholdsIn,
    created_by: str | None = None,
    orchestrator: QAOrchestratorAgent | None = None,
) -> RegressionRun:
    """Run baseline vs candidate models/prompts over isolated reference cases and evaluate promotion gates."""
    await db.refresh(criteria_set, attribute_names=["items"])
    cand_prompt = candidate_prompt_version or prompt_version

    run = RegressionRun(
        organization_id=organization_id,
        dataset_id=dataset.id,
        name=name,
        baseline_model=baseline_model,
        candidate_model=candidate_model,
        prompt_version_id=prompt_version.id,
        criteria_set_id=criteria_set.id,
        gate_thresholds=thresholds.model_dump(),
        created_by=created_by,
    )
    db.add(run)
    await db.flush()

    orchestrator = orchestrator or QAOrchestratorAgent()
    baseline_records: list[dict] = []
    candidate_records: list[dict] = []
    case_results: list[dict] = []

    for case in cases:
        _, _, base_out = await orchestrator.execute(
            db,
            organization_id=organization_id,
            turns=case.transcript_turns,
            prompt_version=prompt_version,
            criteria_set=criteria_set,
            model_name=baseline_model,
            regression_run_id=run.id,
            persist_evaluation=False,
        )
        _, _, cand_out = await orchestrator.execute(
            db,
            organization_id=organization_id,
            turns=case.transcript_turns,
            prompt_version=cand_prompt,
            criteria_set=criteria_set,
            model_name=candidate_model,
            regression_run_id=run.id,
            persist_evaluation=False,
        )

        def _is_violation(out: dict) -> bool:
            if not out["mandatory_compliance_passed"]:
                return True
            return any(
                c["verdict"]
                in {ClaimVerdict.POLICY_VIOLATION.value, ClaimVerdict.CONTRADICTORY.value}
                for c in out["claims"]
            )

        base_viol = _is_violation(base_out)
        cand_viol = _is_violation(cand_out)

        baseline_records.append(
            {
                "expected_passed": case.expected_passed,
                "actual_passed": base_out["passed"],
                "expected_violation": case.expected_compliance_violation,
                "actual_violation": base_viol,
                "expected_score": case.expected_overall_score,
                "actual_score": base_out["overall_score"],
                "latency_ms": base_out["latency_ms"],
                "cost_usd": base_out["estimated_cost_usd"],
                "tokens": base_out["input_tokens"] + base_out["output_tokens"],
            }
        )
        candidate_records.append(
            {
                "expected_passed": case.expected_passed,
                "actual_passed": cand_out["passed"],
                "expected_violation": case.expected_compliance_violation,
                "actual_violation": cand_viol,
                "expected_score": case.expected_overall_score,
                "actual_score": cand_out["overall_score"],
                "latency_ms": cand_out["latency_ms"],
                "cost_usd": cand_out["estimated_cost_usd"],
                "tokens": cand_out["input_tokens"] + cand_out["output_tokens"],
            }
        )

        case_results.append(
            {
                "case_id": case.id,
                "title": case.title,
                "scenario_category": case.scenario_category,
                "expected_passed": case.expected_passed,
                "expected_compliance_violation": case.expected_compliance_violation,
                "expected_overall_score": case.expected_overall_score,
                "baseline": {
                    "score": base_out["overall_score"],
                    "passed": base_out["passed"],
                    "violation_detected": base_viol,
                    "latency_ms": base_out["latency_ms"],
                    "cost_usd": base_out["estimated_cost_usd"],
                },
                "candidate": {
                    "score": cand_out["overall_score"],
                    "passed": cand_out["passed"],
                    "violation_detected": cand_viol,
                    "latency_ms": cand_out["latency_ms"],
                    "cost_usd": cand_out["estimated_cost_usd"],
                },
                "regression_missed_violation": bool(
                    case.expected_compliance_violation and base_viol and not cand_viol
                ),
            }
        )

    base_metrics = _compute_metrics(baseline_records)
    base_metrics["prompt_version_number"] = prompt_version.version_number
    cand_metrics = _compute_metrics(candidate_records)
    cand_metrics["prompt_version_number"] = cand_prompt.version_number

    failures: list[str] = []
    if cand_metrics["accuracy"] < thresholds.min_accuracy:
        failures.append(
            f"Accuracy {cand_metrics['accuracy']:.2f} < gate {thresholds.min_accuracy:.2f}"
        )
    if cand_metrics["compliance_recall"] < thresholds.min_compliance_recall:
        failures.append(
            f"Compliance violation recall {cand_metrics['compliance_recall']:.2f} < gate {thresholds.min_compliance_recall:.2f}"
        )
    if cand_metrics["score_mae"] > thresholds.max_score_mae:
        failures.append(
            f"Score MAE {cand_metrics['score_mae']:.2f} > max allowed {thresholds.max_score_mae:.2f}"
        )
    if cand_metrics["human_agreement"] < thresholds.min_human_agreement:
        failures.append(
            f"Human agreement {cand_metrics['human_agreement']:.2f} < gate {thresholds.min_human_agreement:.2f}"
        )

    gate_passed = len(failures) == 0
    blocked_reason = None
    if not gate_passed:
        cost_pct = 0.0
        if base_metrics["total_cost_usd"] > 0:
            cost_pct = (
                (base_metrics["total_cost_usd"] - cand_metrics["total_cost_usd"])
                / base_metrics["total_cost_usd"]
            ) * 100.0
        blocked_reason = (
            f"Promotion BLOCKED for {candidate_model} (despite {cost_pct:.1f}% cost savings): "
            + "; ".join(failures)
        )

    # Re-fetch run cleanly in case inner commits detached
    refreshed = (
        await db.execute(
            select(RegressionRun)
            .options(selectinload(RegressionRun.organization) if hasattr(RegressionRun, "organization") else selectinload("*"))
            .where(RegressionRun.id == run.id)
        )
    ).scalar_one_or_none()
    target = refreshed or run
    target.baseline_metrics = base_metrics
    target.candidate_metrics = cand_metrics
    target.gate_passed = gate_passed
    target.promotion_blocked_reason = blocked_reason
    target.case_results = case_results
    await db.commit()
    await db.refresh(target)
    return target
