"""Domain enums shared across ORM models, Pydantic schemas, and services."""

from enum import Enum


class UserRole(str, Enum):
    SUPER_ADMIN = "super_admin"
    ORG_ADMIN = "org_admin"
    QUALITY_MANAGER = "quality_manager"
    REVIEWER = "reviewer"
    SUPPORT_AGENT = "support_agent"


class ConversationChannel(str, Enum):
    PHONE = "phone"
    EMAIL = "email"
    CHAT = "chat"


class SourceFormat(str, Enum):
    JSON = "json"
    CSV = "csv"
    TXT = "txt"
    SEED = "seed"


class KnowledgeCategory(str, Enum):
    POLICY = "policy"
    FAQ = "faq"
    PRODUCT_DOC = "product_doc"
    REFUND_GUIDELINE = "refund_guideline"


class ConfigStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    DEAD_LETTER = "dead_letter"


class ClaimVerdict(str, Enum):
    VERIFIED = "VERIFIED"
    UNSUPPORTED = "UNSUPPORTED"
    CONTRADICTORY = "CONTRADICTORY"
    POLICY_VIOLATION = "POLICY_VIOLATION"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class HumanReviewDecision(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    OVERRIDDEN = "overridden"


class TriagePriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"
