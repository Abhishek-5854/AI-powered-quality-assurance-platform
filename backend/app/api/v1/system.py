"""System configuration discovery endpoints (active AI provider and configured models)."""

from fastapi import APIRouter, Depends

from app.core.config import get_settings
from app.core.deps import TenantContext, require_roles
from app.core.rbac import ALL_ROLES

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/models", response_model=dict)
async def get_configured_models(
    _ctx: TenantContext = Depends(require_roles(*ALL_ROLES)),
) -> dict:
    """Return active AI provider mode and model choices from runtime configuration."""
    settings = get_settings()
    mode = settings.AI_PROVIDER_MODE.lower()

    if mode == "bedrock":
        baseline = settings.BEDROCK_BASELINE_MODEL
        candidate = settings.BEDROCK_CANDIDATE_MODEL
        configured = [m.strip() for m in settings.BEDROCK_AVAILABLE_MODELS.split(",") if m.strip()]
        models = list(dict.fromkeys([baseline, candidate, settings.BEDROCK_FALLBACK_MODEL, *configured]))
    else:
        baseline = settings.GEMINI_BASELINE_MODEL
        candidate = settings.GEMINI_CANDIDATE_MODEL
        configured = [m.strip() for m in settings.GEMINI_AVAILABLE_MODELS.split(",") if m.strip()]
        models = list(dict.fromkeys([baseline, candidate, settings.GEMINI_FALLBACK_MODEL, *configured]))

    return {
        "provider_mode": mode,
        "baseline_model": baseline,
        "candidate_model": candidate,
        "models": models,
    }
