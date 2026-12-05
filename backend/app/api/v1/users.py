"""Tenant-isolated user management endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import TenantContext, require_roles
from app.core.rbac import CONFIG_READ_ROLES, USER_ADMIN_ROLES
from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.tenancy import User
from app.schemas.auth import UserCreate, UserOut, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserOut])
async def list_users(
    ctx: TenantContext = Depends(require_roles(*CONFIG_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[UserOut]:
    """List users inside the active organization."""
    stmt = select(User).order_by(User.created_at)
    if ctx.role == UserRole.SUPER_ADMIN and not ctx.organization_id:
        result = await db.execute(stmt)
    else:
        org_id = ctx.require_org_id()
        result = await db.execute(stmt.where(User.organization_id == org_id))
    return [UserOut.model_validate(u) for u in result.scalars().all()]


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreate,
    ctx: TenantContext = Depends(require_roles(*USER_ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    """Create a user within the caller's organization (Super Admin may target any org)."""
    if ctx.role != UserRole.SUPER_ADMIN:
        if payload.role == UserRole.SUPER_ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Organization Admins cannot create Super Admin users.",
            )
        target_org_id = ctx.require_org_id()
        if payload.organization_id and payload.organization_id != target_org_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot create users in another organization.",
            )
    else:
        if payload.role != UserRole.SUPER_ADMIN and not (
            payload.organization_id or ctx.organization_id
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Non-Super-Admin users must belong to an organization.",
            )
        target_org_id = (
            None
            if payload.role == UserRole.SUPER_ADMIN
            else (payload.organization_id or ctx.organization_id)
        )

    existing = await db.execute(select(User).where(User.email == payload.email.lower()))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"User with email '{payload.email}' already exists.",
        )

    user = User(
        organization_id=target_org_id,
        email=payload.email.lower(),
        full_name=payload.full_name,
        role=payload.role.value,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: str,
    payload: UserUpdate,
    ctx: TenantContext = Depends(require_roles(*USER_ADMIN_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    """Update a user inside the caller's organization."""
    stmt = select(User).where(User.id == user_id)
    if ctx.role != UserRole.SUPER_ADMIN:
        stmt = stmt.where(User.organization_id == ctx.require_org_id())

    result = await db.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if (
        payload.role == UserRole.SUPER_ADMIN
        and ctx.role != UserRole.SUPER_ADMIN
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Super Admin may assign the super_admin role.",
        )

    updates = payload.model_dump(exclude_unset=True)
    if "role" in updates and updates["role"] is not None:
        updates["role"] = updates["role"].value

    for field, value in updates.items():
        setattr(user, field, value)

    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)
