"""Reference Datasets and AI Regression Testing + Promotion Gate endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.deps import TenantContext, require_roles
from app.core.rbac import CONFIG_READ_ROLES, HUMAN_REVIEW_ROLES, REGRESSION_MANAGE_ROLES
from app.models.configuration import PromptVersion
from app.models.regression import ReferenceCase, ReferenceDataset, RegressionRun
from app.schemas.evaluations import (
    ReferenceCaseCreate,
    ReferenceCaseOut,
    ReferenceDatasetCreate,
    ReferenceDatasetDetailOut,
    ReferenceDatasetOut,
    RegressionRunOut,
    RegressionRunRequest,
)
from app.services.job_queue import resolve_eval_configs
from app.services.regression_engine import execute_regression_benchmark

router = APIRouter(tags=["datasets-and-regression"])


@router.get("/datasets", response_model=list[ReferenceDatasetOut])
async def list_datasets(
    ctx: TenantContext = Depends(require_roles(*CONFIG_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[ReferenceDatasetOut]:
    """List isolated reference datasets for the active organization."""
    org_id = ctx.require_org_id()
    rows = (
        await db.execute(
            select(ReferenceDataset, func.count(ReferenceCase.id).label("case_count"))
            .outerjoin(ReferenceCase, ReferenceCase.dataset_id == ReferenceDataset.id)
            .where(ReferenceDataset.organization_id == org_id)
            .group_by(ReferenceDataset.id)
            .order_by(ReferenceDataset.created_at.desc())
        )
    ).all()
    results: list[ReferenceDatasetOut] = []
    for ds, cnt in rows:
        out = ReferenceDatasetOut.model_validate(ds)
        out.case_count = int(cnt or 0)
        results.append(out)
    return results


@router.post("/datasets", response_model=ReferenceDatasetOut, status_code=status.HTTP_201_CREATED)
async def create_dataset(
    payload: ReferenceDatasetCreate,
    ctx: TenantContext = Depends(require_roles(*HUMAN_REVIEW_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ReferenceDatasetOut:
    """Create a reference dataset separate from production evaluations."""
    org_id = ctx.require_org_id()
    ds = ReferenceDataset(
        organization_id=org_id,
        name=payload.name,
        description=payload.description,
        created_by=ctx.user.id,
    )
    db.add(ds)
    await db.commit()
    await db.refresh(ds)
    return ReferenceDatasetOut.model_validate(ds)


@router.get("/datasets/{dataset_id}", response_model=ReferenceDatasetDetailOut)
async def get_dataset_detail(
    dataset_id: str,
    ctx: TenantContext = Depends(require_roles(*CONFIG_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ReferenceDatasetDetailOut:
    """Get a reference dataset and all gold test cases."""
    org_id = ctx.require_org_id()
    ds = (
        await db.execute(
            select(ReferenceDataset)
            .options(selectinload(ReferenceDataset.cases))
            .where(
                ReferenceDataset.id == dataset_id,
                ReferenceDataset.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not ds:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found.")
    cases = sorted(ds.cases, key=lambda c: c.created_at)
    return ReferenceDatasetDetailOut(
        id=ds.id,
        organization_id=ds.organization_id,
        name=ds.name,
        description=ds.description,
        created_at=ds.created_at,
        case_count=len(cases),
        cases=[ReferenceCaseOut.model_validate(c) for c in cases],
    )


@router.post("/datasets/{dataset_id}/cases", response_model=ReferenceCaseOut, status_code=status.HTTP_201_CREATED)
async def add_reference_case(
    dataset_id: str,
    payload: ReferenceCaseCreate,
    ctx: TenantContext = Depends(require_roles(*HUMAN_REVIEW_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> ReferenceCaseOut:
    """Add an expected-score / expected-compliance gold case to a reference dataset."""
    org_id = ctx.require_org_id()
    ds = (
        await db.execute(
            select(ReferenceDataset).where(
                ReferenceDataset.id == dataset_id,
                ReferenceDataset.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not ds:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found.")

    case = ReferenceCase(
        dataset_id=ds.id,
        organization_id=org_id,
        title=payload.title,
        scenario_category=payload.scenario_category,
        channel=payload.channel.value,
        transcript_turns=payload.transcript_turns,
        expected_overall_score=payload.expected_overall_score,
        expected_passed=payload.expected_passed,
        expected_compliance_violation=payload.expected_compliance_violation,
        expected_claim_verdicts=payload.expected_claim_verdicts,
        expected_evidence_doc_codes=payload.expected_evidence_doc_codes,
        notes=payload.notes,
    )
    db.add(case)
    await db.commit()
    await db.refresh(case)
    return ReferenceCaseOut.model_validate(case)


@router.get("/regression/runs", response_model=list[RegressionRunOut])
async def list_regression_runs(
    ctx: TenantContext = Depends(require_roles(*CONFIG_READ_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> list[RegressionRunOut]:
    """List regression benchmark runs for the active organization."""
    org_id = ctx.require_org_id()
    rows = (
        await db.execute(
            select(RegressionRun)
            .where(RegressionRun.organization_id == org_id)
            .order_by(RegressionRun.created_at.desc())
        )
    ).scalars().all()
    return [RegressionRunOut.model_validate(r) for r in rows]


@router.post("/regression/run", response_model=RegressionRunOut, status_code=status.HTTP_201_CREATED)
async def run_regression(
    payload: RegressionRunRequest,
    ctx: TenantContext = Depends(require_roles(*REGRESSION_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> RegressionRunOut:
    """Benchmark baseline vs candidate configuration on a reference dataset with quality gates."""
    org_id = ctx.require_org_id()
    ds = (
        await db.execute(
            select(ReferenceDataset)
            .options(selectinload(ReferenceDataset.cases))
            .where(
                ReferenceDataset.id == payload.dataset_id,
                ReferenceDataset.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not ds or not ds.cases:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reference dataset not found or contains zero cases.",
        )

    prompt, criteria, _ = await resolve_eval_configs(
        db,
        organization_id=org_id,
        prompt_version_id=payload.prompt_version_id,
        criteria_set_id=payload.criteria_set_id,
        model_name=payload.baseline_model,
    )
    candidate_prompt = prompt
    if payload.candidate_prompt_version_id:
        cp_res = await db.execute(
            select(PromptVersion).where(
                PromptVersion.id == payload.candidate_prompt_version_id,
                PromptVersion.organization_id == org_id,
            )
        )
        candidate_prompt = cp_res.scalar_one_or_none()
        if not candidate_prompt:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Candidate prompt version not found.",
            )

    run = await execute_regression_benchmark(
        db,
        organization_id=org_id,
        dataset=ds,
        cases=sorted(ds.cases, key=lambda c: c.created_at),
        name=payload.name,
        baseline_model=payload.baseline_model,
        candidate_model=payload.candidate_model,
        prompt_version=prompt,
        candidate_prompt_version=candidate_prompt,
        criteria_set=criteria,
        thresholds=payload.gate_thresholds,
        created_by=ctx.user.id,
    )
    return RegressionRunOut.model_validate(run)


@router.post("/regression/runs/{run_id}/promote", response_model=RegressionRunOut)
async def promote_regression_candidate(
    run_id: str,
    ctx: TenantContext = Depends(require_roles(*REGRESSION_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_db),
) -> RegressionRunOut:
    """Promote candidate model configuration ONLY if all quality regression gates passed."""
    org_id = ctx.require_org_id()
    run = (
        await db.execute(
            select(RegressionRun).where(
                RegressionRun.id == run_id,
                RegressionRun.organization_id == org_id,
            )
        )
    ).scalar_one_or_none()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Regression run not found.")

    if not run.gate_passed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=run.promotion_blocked_reason
            or "Promotion blocked: candidate failed configured quality thresholds.",
        )

    if not run.promoted:
        run.promoted = True
        run.promoted_at = datetime.now(UTC)
        # Update default model preference on a new draft/target only if non-published,
        # or record promotion cleanly on the run
        prompt = (
            await db.execute(
                select(PromptVersion).where(PromptVersion.id == run.prompt_version_id)
            )
        ).scalar_one_or_none()
        if prompt and prompt.status == "draft":
            prompt.model_preference = run.candidate_model
        await db.commit()
        await db.refresh(run)

    return RegressionRunOut.model_validate(run)
