"""Versioned evaluation criteria management endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.deps import TenantContext, require_roles
from app.core.rbac import CONFIG_READ_ROLES, CRITERIA_WRITE_ROLES
from app.models.configuration import CriteriaItem, CriteriaSet
from app.models.enums import ConfigStatus
from app.schemas.configuration import CriteriaSetCreate, CriteriaSetOut

router = APIRouter(prefix="/criteria", tags=["criteria"])


async def _load_criteria_set(
    db: AsyncSession, criteria_id: str, org_id: str
) -> CriteriaSet:
    result = await db.execute(
        select(CriteriaSet)
        .options(selectinload(CriteriaSet.items))
        .where(CriteriaSet.id == criteria_id, CriteriaSet.organization_id == org_id)
    )
    criteria_set = result.scalar_one_or_none()
    if not criteria_set:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation criteria set not found.",
        )
    return criteria_set


@router.get("", response_model=list[CriteriaSetOut])
async def list_criteria_sets(
    status_filter: ConfigStatus | None = Query(default=None, alias="status"),
    ctx: TenantContext = Depends(require_roles(*CONFIG_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[CriteriaSetOut]:
    """List versioned criteria sets for the active organization."""
    org_id = ctx.require_org_id()
    stmt = (
        select(CriteriaSet)
        .options(selectinload(CriteriaSet.items))
        .where(CriteriaSet.organization_id == org_id)
        .order_by(CriteriaSet.name, CriteriaSet.version_number.desc())
    )
    if status_filter:
        stmt = stmt.where(CriteriaSet.status == status_filter.value)

    result = await db.execute(stmt)
    return [CriteriaSetOut.model_validate(cs) for cs in result.scalars().all()]


@router.post("", response_model=CriteriaSetOut, status_code=status.HTTP_201_CREATED)
async def create_criteria_set(
    payload: CriteriaSetCreate,
    ctx: TenantContext = Depends(require_roles(*CRITERIA_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> CriteriaSetOut:
    """Create a new versioned criteria set (auto-incrementing version if name exists)."""
    org_id = ctx.require_org_id()

    max_ver_res = await db.execute(
        select(func.max(CriteriaSet.version_number)).where(
            CriteriaSet.organization_id == org_id,
            CriteriaSet.name == payload.name,
        )
    )
    next_version = (max_ver_res.scalar_one_or_none() or 0) + 1

    criteria_set = CriteriaSet(
        organization_id=org_id,
        name=payload.name,
        version_number=next_version,
        status=ConfigStatus.DRAFT.value,
        pass_threshold=payload.pass_threshold,
        description=payload.description,
        created_by=ctx.user.id,
    )
    for idx, item in enumerate(payload.items):
        criteria_set.items.append(
            CriteriaItem(
                key=item.key,
                name=item.name,
                description=item.description,
                weight=item.weight,
                pass_threshold=item.pass_threshold,
                is_mandatory_compliance=item.is_mandatory_compliance,
                sort_order=item.sort_order or idx,
            )
        )

    db.add(criteria_set)
    await db.commit()
    loaded = await _load_criteria_set(db, criteria_set.id, org_id)
    return CriteriaSetOut.model_validate(loaded)


@router.patch("/{criteria_id}", response_model=CriteriaSetOut)
async def update_draft_criteria_set(
    criteria_id: str,
    payload: CriteriaSetCreate,
    ctx: TenantContext = Depends(require_roles(*CRITERIA_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> CriteriaSetOut:
    """Update a draft criteria set's items/weights. Published or archived sets are immutable."""
    org_id = ctx.require_org_id()
    target = await _load_criteria_set(db, criteria_id, org_id)
    if target.status != ConfigStatus.DRAFT.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Published or archived criteria sets are immutable. Create a new version instead.",
        )

    target.description = payload.description
    target.pass_threshold = payload.pass_threshold
    target.items.clear()
    await db.flush()

    for idx, item in enumerate(payload.items):
        target.items.append(
            CriteriaItem(
                key=item.key,
                name=item.name,
                description=item.description,
                weight=item.weight,
                pass_threshold=item.pass_threshold,
                is_mandatory_compliance=item.is_mandatory_compliance,
                sort_order=item.sort_order or idx,
            )
        )

    await db.commit()
    loaded = await _load_criteria_set(db, target.id, org_id)
    return CriteriaSetOut.model_validate(loaded)


@router.post("/{criteria_id}/new-version", response_model=CriteriaSetOut, status_code=status.HTTP_201_CREATED)
async def clone_criteria_new_version(
    criteria_id: str,
    payload: CriteriaSetCreate | None = None,
    ctx: TenantContext = Depends(require_roles(*CRITERIA_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> CriteriaSetOut:
    """Create an editable draft next-version from an existing criteria set without mutating history."""
    org_id = ctx.require_org_id()
    source = await _load_criteria_set(db, criteria_id, org_id)

    max_ver_res = await db.execute(
        select(func.max(CriteriaSet.version_number)).where(
            CriteriaSet.organization_id == org_id,
            CriteriaSet.name == source.name,
        )
    )
    next_version = (max_ver_res.scalar_one_or_none() or source.version_number) + 1

    new_set = CriteriaSet(
        organization_id=org_id,
        name=source.name,
        version_number=next_version,
        status=ConfigStatus.DRAFT.value,
        pass_threshold=payload.pass_threshold if payload else source.pass_threshold,
        description=payload.description if payload else source.description,
        created_by=ctx.user.id,
    )
    if payload:
        for idx, item in enumerate(payload.items):
            new_set.items.append(
                CriteriaItem(
                    key=item.key,
                    name=item.name,
                    description=item.description,
                    weight=item.weight,
                    pass_threshold=item.pass_threshold,
                    is_mandatory_compliance=item.is_mandatory_compliance,
                    sort_order=item.sort_order or idx,
                )
            )
    else:
        for item in source.items:
            new_set.items.append(
                CriteriaItem(
                    key=item.key,
                    name=item.name,
                    description=item.description,
                    weight=item.weight,
                    pass_threshold=item.pass_threshold,
                    is_mandatory_compliance=item.is_mandatory_compliance,
                    sort_order=item.sort_order,
                )
            )

    db.add(new_set)
    await db.commit()
    loaded = await _load_criteria_set(db, new_set.id, org_id)
    return CriteriaSetOut.model_validate(loaded)


@router.post("/{criteria_id}/publish", response_model=CriteriaSetOut)
async def publish_criteria_set(
    criteria_id: str,
    ctx: TenantContext = Depends(require_roles(*CRITERIA_WRITE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> CriteriaSetOut:
    """Publish a draft criteria version and archive earlier published versions of the same rubric."""
    org_id = ctx.require_org_id()
    target = await _load_criteria_set(db, criteria_id, org_id)
    if target.status == ConfigStatus.PUBLISHED.value:
        return CriteriaSetOut.model_validate(target)

    prior_res = await db.execute(
        select(CriteriaSet).where(
            CriteriaSet.organization_id == org_id,
            CriteriaSet.name == target.name,
            CriteriaSet.status == ConfigStatus.PUBLISHED.value,
        )
    )
    for prior in prior_res.scalars().all():
        prior.status = ConfigStatus.ARCHIVED.value

    target.status = ConfigStatus.PUBLISHED.value
    target.published_at = datetime.now(UTC)
    await db.commit()

    loaded = await _load_criteria_set(db, target.id, org_id)
    return CriteriaSetOut.model_validate(loaded)
