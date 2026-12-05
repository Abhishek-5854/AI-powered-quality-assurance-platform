"""Deterministic weighted scoring, mandatory compliance gating, FinOps cost, and triage."""

from dataclasses import dataclass

from app.core.config import get_settings
from app.models.enums import ClaimVerdict, TriagePriority


@dataclass
class DeterministicScoreResult:
    overall_score: float
    passed: bool
    mandatory_compliance_passed: bool
    criterion_results: list[dict]
    criteria_snapshot: list[dict]


def compute_deterministic_score(
    *,
    raw_assessments: list[dict],
    criteria_items: list[dict],
    overall_pass_threshold: float,
    claim_verdicts: list[dict],
) -> DeterministicScoreResult:
    """Compute weighted overall score and mandatory compliance pass/fail deterministically in Python."""
    by_key = {a["criterion_key"]: a for a in raw_assessments}
    total_weight = sum(float(item["weight"]) for item in criteria_items) or 1.0

    weighted_sum = 0.0
    mandatory_ok = True
    normalized_results: list[dict] = []
    snapshot: list[dict] = []

    for item in criteria_items:
        key = item["key"]
        weight = float(item["weight"])
        threshold = float(item["pass_threshold"])
        is_mandatory = bool(item.get("is_mandatory_compliance", False))

        assessment = by_key.get(key, {})
        raw_score = float(assessment.get("score", 0.0))
        clamped_score = round(max(0.0, min(100.0, raw_score)), 2)
        item_passed = clamped_score >= threshold

        if is_mandatory and not item_passed:
            mandatory_ok = False

        weighted_sum += clamped_score * (weight / total_weight)

        normalized_results.append(
            {
                "criterion_key": key,
                "criterion_name": item["name"],
                "weight": weight,
                "pass_threshold": threshold,
                "is_mandatory_compliance": is_mandatory,
                "score": clamped_score,
                "passed": item_passed,
                "explanation": assessment.get("explanation", ""),
                "relevant_excerpts": assessment.get("relevant_excerpts", []),
                "cited_doc_codes": assessment.get("cited_doc_codes", []),
            }
        )
        snapshot.append(
            {
                "key": key,
                "name": item["name"],
                "weight": weight,
                "pass_threshold": threshold,
                "is_mandatory_compliance": is_mandatory,
            }
        )

    # Hard compliance gate: verified POLICY_VIOLATION or CONTRADICTORY claim fails compliance
    for claim in claim_verdicts:
        if claim.get("verdict") in {
            ClaimVerdict.POLICY_VIOLATION.value,
            ClaimVerdict.CONTRADICTORY.value,
        }:
            mandatory_ok = False

    overall_score = round(weighted_sum, 2)
    overall_passed = bool(overall_score >= overall_pass_threshold and mandatory_ok)

    return DeterministicScoreResult(
        overall_score=overall_score,
        passed=overall_passed,
        mandatory_compliance_passed=mandatory_ok,
        criterion_results=normalized_results,
        criteria_snapshot=snapshot,
    )


def compute_estimated_cost_usd(
    model_name: str, input_tokens: int, output_tokens: int
) -> float:
    """Deterministically calculate USD cost from token counts and configured pricing table."""
    settings = get_settings()
    pricing = settings.MODEL_PRICING_USD.get(
        model_name, {"input_per_1m": 0.15, "output_per_1m": 0.60}
    )
    cost = (input_tokens / 1_000_000.0) * pricing["input_per_1m"] + (
        output_tokens / 1_000_000.0
    ) * pricing["output_per_1m"]
    return round(cost, 6)


def compute_triage_priority(
    *,
    overall_score: float,
    pass_threshold: float,
    passed: bool,
    mandatory_compliance_passed: bool,
    claim_verdicts: list[dict],
    injection_detected: bool,
) -> tuple[str, list[str]]:
    """Smart triage routing for the Human Review Queue."""
    reasons: list[str] = []
    verdict_set = {c.get("verdict") for c in claim_verdicts}

    if injection_detected:
        reasons.append("Prompt injection attempt detected in transcript")
    if ClaimVerdict.POLICY_VIOLATION.value in verdict_set:
        reasons.append("Policy violation flagged in agent claims")
    if not mandatory_compliance_passed:
        reasons.append("Mandatory compliance check failed")
    if ClaimVerdict.CONTRADICTORY.value in verdict_set:
        reasons.append("Agent statement contradicted KB documentation")
    if ClaimVerdict.INSUFFICIENT_EVIDENCE.value in verdict_set:
        reasons.append("Insufficient KB evidence for one or more claims")
    if not passed:
        reasons.append(f"Overall score {overall_score} below threshold {pass_threshold}")
    if abs(overall_score - pass_threshold) <= 5.0:
        reasons.append("Borderline score near pass/fail threshold")
    if ClaimVerdict.UNSUPPORTED.value in verdict_set:
        reasons.append("Unsupported agent claim requires verification")

    if injection_detected or ClaimVerdict.POLICY_VIOLATION.value in verdict_set:
        return TriagePriority.CRITICAL.value, reasons
    if (
        not passed
        or not mandatory_compliance_passed
        or ClaimVerdict.CONTRADICTORY.value in verdict_set
        or ClaimVerdict.INSUFFICIENT_EVIDENCE.value in verdict_set
    ):
        return TriagePriority.HIGH.value, reasons
    if reasons:
        return TriagePriority.MEDIUM.value, reasons
    return TriagePriority.LOW.value, ["Routine pass — low risk"]
