"""Export all SQLAlchemy ORM models so Alembic and metadata discovery find every table."""

from app.core.database import Base
from app.models.configuration import CriteriaItem, CriteriaSet, PromptVersion
from app.models.conversation import Conversation, ConversationTurn
from app.models.evaluation import (
    Evaluation,
    EvaluationBatch,
    EvaluationClaim,
    EvaluationJob,
    HumanReview,
)
from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.models.regression import (
    EvaluationExecution,
    ReferenceCase,
    ReferenceDataset,
    RegressionRun,
)
from app.models.tenancy import Organization, User

__all__ = [
    "Base",
    "Organization",
    "User",
    "KnowledgeDocument",
    "DocumentChunk",
    "Conversation",
    "ConversationTurn",
    "CriteriaSet",
    "CriteriaItem",
    "PromptVersion",
    "EvaluationBatch",
    "EvaluationJob",
    "Evaluation",
    "EvaluationClaim",
    "HumanReview",
    "ReferenceDataset",
    "ReferenceCase",
    "RegressionRun",
    "EvaluationExecution",
]
