"""Aggregate v1 API routers."""

from fastapi import APIRouter

from app.api.v1 import auth, criteria, organizations, prompts, users

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(organizations.router)
api_router.include_router(users.router)
api_router.include_router(criteria.router)
api_router.include_router(prompts.router)
