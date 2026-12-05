"""FastAPI dependencies for authentication, tenant isolation, and RBAC."""

from dataclasses import dataclass
from typing import Callable

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.enums import UserRole
from app.models.tenancy import Organization, User

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class TenantContext:
    """Verified actor and strictly resolved organization scope."""

    user: User
    role: UserRole
    organization_id: str | None

    def require_org_id(self) -> str:
        """Ensure an organization context is active (required for all tenant-scoped ops)."""
        if not self.organization_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Organization context is required. Super Admin must supply X-Organization-Id.",
            )
        return self.organization_id


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Decode Bearer JWT and load active user from database."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = payload.get("sub")
        if not user_id:
            raise ValueError("Missing subject in token")
    except (jwt.PyJWTError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or not found.",
        )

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

    return user


async def get_tenant_context(
    current_user: User = Depends(get_current_user),
    x_organization_id: str | None = Header(default=None, alias="X-Organization-Id"),
    db: AsyncSession = Depends(get_db),
) -> TenantContext:
    """Resolve strict organization isolation. Non-Super-Admins cannot switch tenants."""
    role = UserRole(current_user.role)

    if role == UserRole.SUPER_ADMIN:
        if x_organization_id:
            org_res = await db.execute(
                select(Organization).where(Organization.id == x_organization_id)
            )
            if not org_res.scalar_one_or_none():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target organization not found.",
                )
        return TenantContext(
            user=current_user,
            role=role,
            organization_id=x_organization_id or current_user.organization_id,
        )

    # Strict cross-tenant protection: reject forged X-Organization-Id headers
    if x_organization_id and x_organization_id != current_user.organization_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-organization access is forbidden.",
        )

    return TenantContext(
        user=current_user,
        role=role,
        organization_id=current_user.organization_id,
    )


def require_roles(*allowed_roles: UserRole) -> Callable:
    """Dependency enforcing API-level role permissions."""
    allowed_set = set(allowed_roles)

    async def _guard(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if ctx.role not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{ctx.role.value}' is not authorized for this action.",
            )
        return ctx

    return _guard
