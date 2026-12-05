"""AI Observability execution log and subagent trace inspection endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import TenantContext, require_roles
from app.core.rbac import OBSERVABILITY_READ_ROLES
from app.models.regression import EvaluationExecution
from app.schemas.jobs import ExecutionOut

router = APIRouter(prefix="/observability", tags=["observability"])


@router.get("/executions", response_model=list[ExecutionOut])
async def list_executions(
    status_filter: str | None = Query(default=None, alias="status"),
    model_name: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    ctx: TenantContext = Depends(require_roles(*OBSERVABILITY_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[ExecutionOut]:
    """List AI evaluation execution logs for the active organization."""
    org_id = ctx.require_org_id()
    stmt = (
        select(EvaluationExecution)
        .where(EvaluationExecution.organization_id == org_id)
        .order_by(EvaluationExecution.created_at.desc())
        .limit(limit)
    )
    if status_filter:
        stmt = stmt.where(EvaluationExecution.status == status_filter)
    if model_name:
        stmt = stmt.where(EvaluationExecution.model_name == model_name)

    rows = (await db.execute(stmt)).scalars().all()
    return [ExecutionOut.model_validate(r) for r in rows]


@router.get("/executions/{execution_id}", response_model=ExecutionOut)
async def get_execution_detail(
    execution_id: str,
    ctx: TenantContext = Depends(require_roles(*OBSERVABILITY_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ExecutionOut:
    """Inspect a single AI execution trace including subagent stage waterfall and errors."""
    org_id = ctx.require_org_id()
    row = (
        await db.execute(
            select(EvaluationExecution).where(
                EvaluationExecution.id == execution_id,
                EvaluationExecution.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Execution trace not found.",
        )
    return ExecutionOut.model_validate(row)
