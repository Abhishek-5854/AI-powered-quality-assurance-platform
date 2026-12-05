"""Reference datasets, regression testing gates, and AI observability execution traces."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(UTC)


class ReferenceDataset(Base):
    __tablename__ = "reference_datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    cases: Mapped[list["ReferenceCase"]] = relationship(
        back_populates="dataset",
        cascade="all, delete-orphan",
    )


class ReferenceCase(Base):
    __tablename__ = "reference_cases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    dataset_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("reference_datasets.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    scenario_category: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    channel: Mapped[str] = mapped_column(String(20), default="chat", nullable=False)
    transcript_turns: Mapped[list] = mapped_column(JSON, default=list)
    expected_overall_score: Mapped[float] = mapped_column(Float, nullable=False)
    expected_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    expected_compliance_violation: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    expected_claim_verdicts: Mapped[list] = mapped_column(JSON, default=list)
    expected_evidence_doc_codes: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    dataset: Mapped[ReferenceDataset] = relationship(back_populates="cases")


class RegressionRun(Base):
    __tablename__ = "regression_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    dataset_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("reference_datasets.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    baseline_model: Mapped[str] = mapped_column(String(80), nullable=False)
    candidate_model: Mapped[str] = mapped_column(String(80), nullable=False)
    prompt_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("prompt_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    criteria_set_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("evaluation_criteria_sets.id", ondelete="RESTRICT"),
        nullable=False,
    )
    gate_thresholds: Mapped[dict] = mapped_column(JSON, default=dict)
    baseline_metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    candidate_metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    gate_passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    promotion_blocked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    case_results: Mapped[list] = mapped_column(JSON, default=list)
    promoted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class EvaluationExecution(Base):
    """Per-run observability log capturing stages, latency, tokens, cost, and errors."""

    __tablename__ = "evaluation_executions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    evaluation_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("evaluations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    regression_run_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("regression_runs.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    trace_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    prompt_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="success", index=True, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    fallback_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    fallback_from_model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    stage_logs: Mapped[list] = mapped_column(JSON, default=list)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
