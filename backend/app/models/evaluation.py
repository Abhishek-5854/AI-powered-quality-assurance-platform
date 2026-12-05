"""Async evaluation jobs, immutable AI evaluations, claims, and human reviews."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import ClaimVerdict, HumanReviewDecision, JobStatus, TriagePriority


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(UTC)


class EvaluationBatch(Base):
    __tablename__ = "evaluation_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), default="Batch Evaluation")
    total_jobs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_jobs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_jobs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancelled_jobs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default=JobStatus.QUEUED.value, index=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class EvaluationJob(Base):
    __tablename__ = "evaluation_jobs"
    __table_args__ = (
        UniqueConstraint("organization_id", "idempotency_key", name="uq_job_org_idempotency"),
        Index("ix_eval_jobs_status_next_run", "status", "next_run_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    batch_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("evaluation_batches.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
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
    model_name: Mapped[str] = mapped_column(String(80), default="gemini-2.5-flash", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default=JobStatus.QUEUED.value, index=True, nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    locked_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Evaluation(Base):
    """Immutable AI evaluation result with deterministic score and frozen version metadata."""

    __tablename__ = "evaluations"
    __table_args__ = (
        Index("ix_evaluations_org_playground", "organization_id", "is_playground"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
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
    # Frozen snapshot of criteria weights, thresholds, and mandatory flags at eval time
    criteria_snapshot: Mapped[list] = mapped_column(JSON, default=list)
    provider: Mapped[str] = mapped_column(String(40), default="mock", nullable=False)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    overall_score: Mapped[float] = mapped_column(Float, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    mandatory_compliance_passed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    criterion_results: Mapped[list] = mapped_column(JSON, default=list)
    summary: Mapped[str] = mapped_column(Text, default="")
    injection_detected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    injection_signals: Mapped[list] = mapped_column(JSON, default=list)
    triage_priority: Mapped[str] = mapped_column(
        String(20), default=TriagePriority.LOW.value, nullable=False
    )
    triage_reasons: Mapped[list] = mapped_column(JSON, default=list)
    is_playground: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    execution_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    claims: Mapped[list["EvaluationClaim"]] = relationship(
        back_populates="evaluation",
        cascade="all, delete-orphan",
    )
    human_review: Mapped["HumanReview | None"] = relationship(
        back_populates="evaluation",
        uselist=False,
        cascade="all, delete-orphan",
    )


class EvaluationClaim(Base):
    __tablename__ = "evaluation_claims"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    evaluation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("evaluations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    turn_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    verdict: Mapped[str] = mapped_column(
        String(32), default=ClaimVerdict.INSUFFICIENT_EVIDENCE.value, index=True, nullable=False
    )
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="")
    cited_chunk_ids: Mapped[list] = mapped_column(JSON, default=list)
    cited_doc_titles: Mapped[list] = mapped_column(JSON, default=list)
    evidence_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    evaluation: Mapped[Evaluation] = relationship(back_populates="claims")


class HumanReview(Base):
    """Human review overlay preserving original AI evaluation scores intact."""

    __tablename__ = "human_reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    evaluation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("evaluations.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    reviewer_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision: Mapped[str] = mapped_column(
        String(24), default=HumanReviewDecision.APPROVED.value, index=True, nullable=False
    )
    adjusted_criterion_scores: Mapped[dict] = mapped_column(JSON, default=dict)
    adjusted_overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    adjusted_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    feedback: Mapped[str] = mapped_column(Text, default="")
    disagreement_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ai_agreement_score: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    evaluation: Mapped[Evaluation] = relationship(back_populates="human_review")
