"""Smoke tests verifying dual-mode schema metadata and FastAPI health check."""

from fastapi.testclient import TestClient

from app import models  # noqa: F401
from app.core.database import Base
from app.main import app as fastapi_app


def test_all_core_tables_registered() -> None:
    expected_tables = {
        "organizations",
        "users",
        "knowledge_documents",
        "document_chunks",
        "conversations",
        "conversation_turns",
        "evaluation_criteria_sets",
        "evaluation_criteria_items",
        "prompt_versions",
        "evaluation_batches",
        "evaluation_jobs",
        "evaluations",
        "evaluation_claims",
        "human_reviews",
        "reference_datasets",
        "reference_cases",
        "regression_runs",
        "evaluation_executions",
    }
    assert expected_tables.issubset(set(Base.metadata.tables.keys()))


def test_health_endpoint() -> None:
    with TestClient(fastapi_app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["db_dialect"] in {"sqlite", "postgresql"}
