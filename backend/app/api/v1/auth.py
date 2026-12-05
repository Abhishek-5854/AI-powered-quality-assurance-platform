"""Authentication endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import TenantContext, get_tenant_context
from app.core.security import create_access_token, verify_password
from app.models.tenancy import Organization, User
from app.schemas.auth import LoginRequest, OrganizationOut, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    """Authenticate user by email + password and issue a tenant-scoped JWT."""
    result = await db.execute(select(User).where(User.email == payload.email.lower()))
    user = result.scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled.",
        )

    org: Organization | None = None
    if user.organization_id:
        org_res = await db.execute(
            select(Organization).where(Organization.id == user.organization_id)
        )
        org = org_res.scalar_one_or_none()
        if not org or not org.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Organization is inactive.",
            )

    token = create_access_token(
        subject=user.id,
        role=user.role,
        organization_id=user.organization_id,
        email=user.email,
    )
    return TokenResponse(
        access_token=token,
        user=UserOut.model_validate(user),
        organization=OrganizationOut.model_validate(org) if org else None,
    )


@router.get("/me", response_model=dict)
async def get_me(
    ctx: TenantContext = Depends(get_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return current authenticated user, active role, and resolved organization."""
    org: Organization | None = None
    if ctx.organization_id:
        org_res = await db.execute(
            select(Organization).where(Organization.id == ctx.organization_id)
        )
        org = org_res.scalar_one_or_none()
    return {
        "user": UserOut.model_validate(ctx.user),
        "active_organization": OrganizationOut.model_validate(org) if org else None,
    }
