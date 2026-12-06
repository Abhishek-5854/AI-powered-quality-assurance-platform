"""Aggregate v1 API routers."""

from fastapi import APIRouter

from app.api.v1 import (
    analytics,
    auth,
    conversations,
    criteria,
    datasets,
    evaluations,
    jobs,
    knowledge,
    observability,
    organizations,
    playground,
    prompts,
    system,
    users,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(organizations.router)
api_router.include_router(users.router)
api_router.include_router(criteria.router)
api_router.include_router(prompts.router)
api_router.include_router(knowledge.router)
api_router.include_router(conversations.router)
api_router.include_router(jobs.router)
api_router.include_router(observability.router)
api_router.include_router(evaluations.router)
api_router.include_router(playground.router)
api_router.include_router(datasets.router)
api_router.include_router(analytics.router)
api_router.include_router(system.router)
