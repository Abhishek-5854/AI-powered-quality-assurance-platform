"""Organization (tenant) management endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import TenantContext, get_tenant_context, require_roles
from app.core.rbac import ORG_MANAGEMENT_ROLES
from app.models.enums import UserRole
from app.models.tenancy import Organization
from app.schemas.auth import OrganizationCreate, OrganizationOut, OrganizationUpdate

router = APIRouter(prefix="/orgs", tags=["organizations"])


@router.get("", response_model=list[OrganizationOut])
async def list_organizations(
    ctx: TenantContext = Depends(get_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> list[OrganizationOut]:
    """Super Admin lists all organizations; tenant users see only their own organization."""
    if ctx.role == UserRole.SUPER_ADMIN:
        result = await db.execute(select(Organization).order_by(Organization.created_at))
        return [OrganizationOut.model_validate(org) for org in result.scalars().all()]

    org_id = ctx.require_org_id()
    result = await db.execute(select(Organization).where(Organization.id == org_id))
    return [OrganizationOut.model_validate(org) for org in result.scalars().all()]


@router.post("", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
async def create_organization(
    payload: OrganizationCreate,
    _ctx: TenantContext = Depends(require_roles(*ORG_MANAGEMENT_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> OrganizationOut:
    """Create a new tenant organization (Super Admin only)."""
    existing = await db.execute(
        select(Organization).where(Organization.slug == payload.slug.lower())
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Organization slug '{payload.slug}' already exists.",
        )

    org = Organization(
        name=payload.name,
        slug=payload.slug.lower(),
        industry=payload.industry,
        description=payload.description,
    )
    db.add(org)
    await db.commit()
    await db.refresh(org)
    return OrganizationOut.model_validate(org)


@router.patch("/{org_id}", response_model=OrganizationOut)
async def update_organization(
    org_id: str,
    payload: OrganizationUpdate,
    _ctx: TenantContext = Depends(require_roles(*ORG_MANAGEMENT_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> OrganizationOut:
    """Update organization attributes (Super Admin only)."""
    result = await db.execute(select(Organization).where(Organization.id == org_id))
    org = result.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(org, field, value)

    await db.commit()
    await db.refresh(org)
    return OrganizationOut.model_validate(org)
