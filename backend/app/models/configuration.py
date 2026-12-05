"""Versioned evaluation criteria and prompt management models."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import ConfigStatus


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(UTC)


class CriteriaSet(Base):
    __tablename__ = "evaluation_criteria_sets"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", "version_number", name="uq_criteria_org_ver"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default=ConfigStatus.DRAFT.value, index=True, nullable=False
    )
    pass_threshold: Mapped[float] = mapped_column(Float, default=75.0, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    items: Mapped[list["CriteriaItem"]] = relationship(
        back_populates="criteria_set",
        cascade="all, delete-orphan",
        order_by="CriteriaItem.sort_order",
    )


class CriteriaItem(Base):
    __tablename__ = "evaluation_criteria_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    criteria_set_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("evaluation_criteria_sets.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False)  # Normalized weights sum to 1.0
    pass_threshold: Mapped[float] = mapped_column(Float, default=70.0, nullable=False)
    is_mandatory_compliance: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    criteria_set: Mapped[CriteriaSet] = relationship(back_populates="items")


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", "version_number", name="uq_prompt_org_ver"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default=ConfigStatus.DRAFT.value, index=True, nullable=False
    )
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    rubric_template: Mapped[str] = mapped_column(Text, nullable=False)
    model_preference: Mapped[str] = mapped_column(String(80), default="gemini-2.5-flash")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
