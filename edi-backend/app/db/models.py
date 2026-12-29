"""Central model import registry so Alembic metadata discovers all tables."""

from app.db.base import Base
from app.modules.audit.models import AuditEvent
from app.modules.auth.models import AuthSession
from app.modules.organizations.models import Organization, OrganizationMembership
from app.modules.users.models import OrganizationInvitation, User

__all__ = [
    "AuditEvent",
    "AuthSession",
    "Base",
    "Organization",
    "OrganizationInvitation",
    "OrganizationMembership",
    "User",
]
