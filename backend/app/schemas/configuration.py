"""Evaluation criteria and prompt versioning schemas."""

from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from app.models.enums import ConfigStatus


class CriteriaItemIn(BaseModel):
    key: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(min_length=4)
    weight: float = Field(gt=0.0, le=1.0)
    pass_threshold: float = Field(default=70.0, ge=0.0, le=100.0)
    is_mandatory_compliance: bool = False
    sort_order: int = 0


class CriteriaItemOut(CriteriaItemIn):
    id: str
    criteria_set_id: str

    model_config = {"from_attributes": True}


class CriteriaSetCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = ""
    pass_threshold: float = Field(default=75.0, ge=0.0, le=100.0)
    items: list[CriteriaItemIn] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_weights_sum_to_one(self) -> "CriteriaSetCreate":
        total_weight = sum(item.weight for item in self.items)
        if abs(total_weight - 1.0) > 0.005:
            raise ValueError(
                f"Criteria weights must sum to 1.0 (received {total_weight:.4f})."
            )
        keys = [item.key for item in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError("Criteria item keys must be unique within a criteria set.")
        return self


class CriteriaSetOut(BaseModel):
    id: str
    organization_id: str
    name: str
    version_number: int
    status: ConfigStatus
    pass_threshold: float
    description: str
    created_by: str | None
    published_at: datetime | None
    created_at: datetime
    items: list[CriteriaItemOut]

    model_config = {"from_attributes": True}


class PromptVersionCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    system_prompt: str = Field(min_length=10)
    rubric_template: str = Field(min_length=10)
    model_preference: str = Field(default="gemini-2.5-flash", max_length=80)
    notes: str = ""


class PromptVersionUpdate(BaseModel):
    system_prompt: str | None = Field(default=None, min_length=10)
    rubric_template: str | None = Field(default=None, min_length=10)
    model_preference: str | None = Field(default=None, max_length=80)
    notes: str | None = None


class PromptVersionNewRevision(BaseModel):
    system_prompt: str | None = Field(default=None, min_length=10)
    rubric_template: str | None = Field(default=None, min_length=10)
    model_preference: str | None = Field(default=None, max_length=80)
    notes: str = ""


class PromptVersionOut(BaseModel):
    id: str
    organization_id: str
    name: str
    version_number: int
    status: ConfigStatus
    system_prompt: str
    rubric_template: str
    model_preference: str
    notes: str
    created_by: str | None
    published_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class PromptTestRequest(BaseModel):
    sample_transcript: str = Field(min_length=10)
    model_name: str | None = None


class PromptTestResponse(BaseModel):
    prompt_id: str
    version_number: int
    model_used: str
    rendered_preview: str
    validation_ok: bool
    note: str
    evaluation_preview: dict | None = None
