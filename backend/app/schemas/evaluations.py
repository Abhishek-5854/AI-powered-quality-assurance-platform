"""Schemas for evaluations, human reviews, model playground, datasets, and regression runs."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import ConversationChannel, HumanReviewDecision


class ResolvedCitationOut(BaseModel):
    chunk_id: str
    document_id: str
    doc_code: str
    doc_title: str
    section_heading: str
    chunk_text: str


class EvaluationClaimOut(BaseModel):
    id: str
    turn_index: int
    claim_text: str
    verdict: str
    confidence: float
    explanation: str
    cited_chunk_ids: list[str]
    cited_doc_titles: list[str]
    evidence_score: float

    model_config = {"from_attributes": True}


class HumanReviewCreate(BaseModel):
    decision: HumanReviewDecision
    adjusted_criterion_scores: dict[str, float] = Field(default_factory=dict)
    feedback: str = Field(default="", max_length=4000)


class HumanReviewOut(BaseModel):
    id: str
    evaluation_id: str
    reviewer_id: str | None
    decision: HumanReviewDecision
    adjusted_criterion_scores: dict[str, float]
    adjusted_overall_score: float | None
    adjusted_passed: bool | None
    feedback: str
    disagreement_count: int
    ai_agreement_score: float
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class EvaluationSummaryOut(BaseModel):
    id: str
    organization_id: str
    conversation_id: str
    conversation_external_id: str = ""
    conversation_channel: str = ""
    conversation_subject: str = ""
    assigned_agent_name: str = ""
    prompt_version_id: str
    criteria_set_id: str
    provider: str
    model_name: str
    overall_score: float
    passed: bool
    mandatory_compliance_passed: bool
    injection_detected: bool
    triage_priority: str
    triage_reasons: list[str]
    execution_id: str | None
    has_human_review: bool = False
    human_decision: str | None = None
    adjusted_overall_score: float | None = None
    created_at: datetime


class EvaluationDetailOut(EvaluationSummaryOut):
    criteria_snapshot: list[dict]
    criterion_results: list[dict]
    summary: str
    injection_signals: list[dict]
    claims: list[EvaluationClaimOut]
    resolved_citations: list[ResolvedCitationOut]
    human_review: HumanReviewOut | None = None
    turns: list[dict] = Field(default_factory=list)


class PlaygroundConfigIn(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    model_name: str = Field(min_length=2, max_length=80)
    prompt_version_id: str | None = None
    criteria_set_id: str | None = None


class PlaygroundCompareRequest(BaseModel):
    conversation_id: str
    configs: list[PlaygroundConfigIn] = Field(min_length=2, max_length=5)


class PlaygroundConfigResultOut(BaseModel):
    label: str
    model_name: str
    prompt_version_id: str
    prompt_version_number: int
    criteria_set_id: str
    execution_id: str
    overall_score: float
    passed: bool
    mandatory_compliance_passed: bool
    criterion_results: list[dict]
    claims: list[dict]
    summary: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float


class PlaygroundCompareResponse(BaseModel):
    conversation_id: str
    results: list[PlaygroundConfigResultOut]


class ReferenceCaseCreate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    scenario_category: str = Field(min_length=2, max_length=64)
    channel: ConversationChannel = ConversationChannel.CHAT
    transcript_turns: list[dict] = Field(min_length=1)
    expected_overall_score: float = Field(ge=0.0, le=100.0)
    expected_passed: bool
    expected_compliance_violation: bool = False
    expected_claim_verdicts: list[str] = Field(default_factory=list)
    expected_evidence_doc_codes: list[str] = Field(default_factory=list)
    notes: str = ""


class ReferenceCaseOut(ReferenceCaseCreate):
    id: str
    dataset_id: str
    organization_id: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ReferenceDatasetCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = ""


class ReferenceDatasetOut(BaseModel):
    id: str
    organization_id: str
    name: str
    description: str
    created_at: datetime
    case_count: int = 0

    model_config = {"from_attributes": True}


class ReferenceDatasetDetailOut(ReferenceDatasetOut):
    cases: list[ReferenceCaseOut] = []


class GateThresholdsIn(BaseModel):
    min_accuracy: float = Field(default=0.80, ge=0.0, le=1.0)
    min_compliance_recall: float = Field(default=0.85, ge=0.0, le=1.0)
    max_score_mae: float = Field(default=12.0, ge=0.0, le=100.0)
    min_human_agreement: float = Field(default=0.85, ge=0.0, le=1.0)


class RegressionRunRequest(BaseModel):
    dataset_id: str
    name: str = Field(default="Model Regression Benchmark", min_length=2, max_length=200)
    baseline_model: str = Field(default="gemini-2.5-flash", max_length=80)
    candidate_model: str = Field(default="gemini-2.5-flash-lite", max_length=80)
    prompt_version_id: str | None = None
    candidate_prompt_version_id: str | None = None
    criteria_set_id: str | None = None
    gate_thresholds: GateThresholdsIn = Field(default_factory=GateThresholdsIn)


class RegressionRunOut(BaseModel):
    id: str
    organization_id: str
    dataset_id: str
    name: str
    baseline_model: str
    candidate_model: str
    prompt_version_id: str
    criteria_set_id: str
    gate_thresholds: dict
    baseline_metrics: dict
    candidate_metrics: dict
    gate_passed: bool
    promotion_blocked_reason: str | None
    case_results: list[dict]
    promoted: bool
    promoted_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}
