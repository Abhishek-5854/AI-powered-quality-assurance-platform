"""Prompt management and immutable versioning endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.orchestrator import QAOrchestratorAgent
from app.core.database import get_db
from app.core.deps import TenantContext, require_roles
from app.core.rbac import CONFIG_READ_ROLES, PROMPT_WRITE_ROLES
from app.models.configuration import CriteriaSet, PromptVersion
from app.models.enums import ConfigStatus
from app.schemas.configuration import (
    PromptTestRequest,
    PromptTestResponse,
    PromptVersionCreate,
    PromptVersionNewRevision,
    PromptVersionOut,
    PromptVersionUpdate,
)

router = APIRouter(prefix="/prompts", tags=["prompts"])


async def _get_org_prompt(
    db: AsyncSession, prompt_id: str, org_id: str
) -> PromptVersion:
    result = await db.execute(
        select(PromptVersion).where(
            PromptVersion.id == prompt_id,
            PromptVersion.organization_id == org_id,
        )
    )
    prompt = result.scalar_one_or_none()
    if not prompt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prompt version not found.",
        )
    return prompt


@router.get("", response_model=list[PromptVersionOut])
async def list_prompts(
    status_filter: ConfigStatus | None = Query(default=None, alias="status"),
    ctx: TenantContext = Depends(require_roles(*CONFIG_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[PromptVersionOut]:
    """List prompt versions within the active organization."""
    org_id = ctx.require_org_id()
    stmt = (
        select(PromptVersion)
        .where(PromptVersion.organization_id == org_id)
        .order_by(PromptVersion.name, PromptVersion.version_number.desc())
    )
    if status_filter:
        stmt = stmt.where(PromptVersion.status == status_filter.value)

    result = await db.execute(stmt)
    return [PromptVersionOut.model_validate(p) for p in result.scalars().all()]


@router.post("", response_model=PromptVersionOut, status_code=status.HTTP_201_CREATED)
async def create_prompt(
    payload: PromptVersionCreate,
    ctx: TenantContext = Depends(require_roles(*PROMPT_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> PromptVersionOut:
    """Create a draft prompt version (version auto-increments if name already exists)."""
    org_id = ctx.require_org_id()
    max_ver_res = await db.execute(
        select(func.max(PromptVersion.version_number)).where(
            PromptVersion.organization_id == org_id,
            PromptVersion.name == payload.name,
        )
    )
    next_version = (max_ver_res.scalar_one_or_none() or 0) + 1

    prompt = PromptVersion(
        organization_id=org_id,
        name=payload.name,
        version_number=next_version,
        status=ConfigStatus.DRAFT.value,
        system_prompt=payload.system_prompt,
        rubric_template=payload.rubric_template,
        model_preference=payload.model_preference,
        notes=payload.notes,
        created_by=ctx.user.id,
    )
    db.add(prompt)
    await db.commit()
    await db.refresh(prompt)
    return PromptVersionOut.model_validate(prompt)


@router.patch("/{prompt_id}", response_model=PromptVersionOut)
async def update_draft_prompt(
    prompt_id: str,
    payload: PromptVersionUpdate,
    ctx: TenantContext = Depends(require_roles(*PROMPT_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> PromptVersionOut:
    """Edit a draft prompt. Published or archived prompts are immutable."""
    org_id = ctx.require_org_id()
    prompt = await _get_org_prompt(db, prompt_id, org_id)
    if prompt.status != ConfigStatus.DRAFT.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Published or archived prompts are immutable. Create a new version instead.",
        )

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(prompt, field, value)

    await db.commit()
    await db.refresh(prompt)
    return PromptVersionOut.model_validate(prompt)


@router.post("/{prompt_id}/new-version", response_model=PromptVersionOut, status_code=status.HTTP_201_CREATED)
async def create_new_prompt_version(
    prompt_id: str,
    payload: PromptVersionNewRevision | None = None,
    ctx: TenantContext = Depends(require_roles(*PROMPT_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> PromptVersionOut:
    """Fork a new draft version from an existing prompt version."""
    org_id = ctx.require_org_id()
    source = await _get_org_prompt(db, prompt_id, org_id)

    max_ver_res = await db.execute(
        select(func.max(PromptVersion.version_number)).where(
            PromptVersion.organization_id == org_id,
            PromptVersion.name == source.name,
        )
    )
    next_version = (max_ver_res.scalar_one_or_none() or source.version_number) + 1

    new_prompt = PromptVersion(
        organization_id=org_id,
        name=source.name,
        version_number=next_version,
        status=ConfigStatus.DRAFT.value,
        system_prompt=(
            payload.system_prompt
            if payload and payload.system_prompt
            else source.system_prompt
        ),
        rubric_template=(
            payload.rubric_template
            if payload and payload.rubric_template
            else source.rubric_template
        ),
        model_preference=(
            payload.model_preference
            if payload and payload.model_preference
            else source.model_preference
        ),
        notes=payload.notes if payload and payload.notes else source.notes,
        created_by=ctx.user.id,
    )
    db.add(new_prompt)
    await db.commit()
    await db.refresh(new_prompt)
    return PromptVersionOut.model_validate(new_prompt)


@router.post("/{prompt_id}/publish", response_model=PromptVersionOut)
async def publish_prompt(
    prompt_id: str,
    ctx: TenantContext = Depends(require_roles(*PROMPT_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> PromptVersionOut:
    """Publish a prompt version (makes it immutable and archives prior published version)."""
    org_id = ctx.require_org_id()
    target = await _get_org_prompt(db, prompt_id, org_id)
    if target.status == ConfigStatus.PUBLISHED.value:
        return PromptVersionOut.model_validate(target)

    prior_res = await db.execute(
        select(PromptVersion).where(
            PromptVersion.organization_id == org_id,
            PromptVersion.name == target.name,
            PromptVersion.status == ConfigStatus.PUBLISHED.value,
        )
    )
    for prior in prior_res.scalars().all():
        prior.status = ConfigStatus.ARCHIVED.value

    target.status = ConfigStatus.PUBLISHED.value
    target.published_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(target)
    return PromptVersionOut.model_validate(target)


@router.post("/{prompt_id}/test", response_model=PromptTestResponse)
async def test_prompt_template(
    prompt_id: str,
    payload: PromptTestRequest,
    ctx: TenantContext = Depends(require_roles(*PROMPT_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> PromptTestResponse:
    """Dry-run render and test a draft or published prompt through QAOrchestratorAgent."""
    org_id = ctx.require_org_id()
    prompt = await _get_org_prompt(db, prompt_id, org_id)
    model_used = payload.model_name or prompt.model_preference
    rendered = (
        f"[SYSTEM]\n{prompt.system_prompt}\n\n"
        f"[RUBRIC]\n{prompt.rubric_template}\n\n"
        f"[UNTRUSTED_TRANSCRIPT]\n{payload.sample_transcript}\n[/UNTRUSTED_TRANSCRIPT]"
    )

    eval_preview: dict | None = None
    criteria_set = (
        await db.execute(
            select(CriteriaSet)
            .options(selectinload(CriteriaSet.items))
            .where(CriteriaSet.organization_id == org_id)
            .order_by(CriteriaSet.published_at.desc(), CriteriaSet.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if criteria_set and criteria_set.items:
        turns = [
            {
                "turn_index": idx,
                "speaker_role": "agent" if "agent:" in ln.lower() else "customer",
                "speaker_name": "Agent" if "agent:" in ln.lower() else "Customer",
                "text": ln.split(":", 1)[-1].strip() if ":" in ln else ln,
            }
            for idx, ln in enumerate(payload.sample_transcript.splitlines())
            if ln.strip()
        ]
        if turns:
            orchestrator = QAOrchestratorAgent()
            _, _, summary = await orchestrator.execute(
                db,
                organization_id=org_id,
                turns=turns,
                prompt_version=prompt,
                criteria_set=criteria_set,
                model_name=model_used,
                persist_evaluation=False,
            )
            eval_preview = summary

    return PromptTestResponse(
        prompt_id=prompt.id,
        version_number=prompt.version_number,
        model_used=model_used,
        rendered_preview=rendered,
        validation_ok=True,
        note="Prompt template tested via QAOrchestratorAgent without polluting production evaluations.",
        evaluation_preview=eval_preview,
    )
