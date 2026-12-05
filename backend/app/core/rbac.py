"""Role-based access control policy definitions for the 5 VeriDesk AI roles."""

from app.models.enums import UserRole

ALL_ROLES = {
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.QUALITY_MANAGER,
    UserRole.REVIEWER,
    UserRole.SUPPORT_AGENT,
}

ORG_MANAGEMENT_ROLES = {UserRole.SUPER_ADMIN}

USER_ADMIN_ROLES = {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN}

CONFIG_READ_ROLES = {
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.QUALITY_MANAGER,
    UserRole.REVIEWER,
}

CRITERIA_WRITE_ROLES = {
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.QUALITY_MANAGER,
}

PROMPT_WRITE_ROLES = {
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.QUALITY_MANAGER,
}

KB_WRITE_ROLES = {
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.QUALITY_MANAGER,
}

CONVERSATION_WRITE_ROLES = {
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.QUALITY_MANAGER,
    UserRole.REVIEWER,
}

EVALUATION_TRIGGER_ROLES = {
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.QUALITY_MANAGER,
    UserRole.REVIEWER,
}

HUMAN_REVIEW_ROLES = {
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.QUALITY_MANAGER,
    UserRole.REVIEWER,
}

REGRESSION_MANAGE_ROLES = {
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.QUALITY_MANAGER,
}

OBSERVABILITY_READ_ROLES = {
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.QUALITY_MANAGER,
    UserRole.REVIEWER,
}
