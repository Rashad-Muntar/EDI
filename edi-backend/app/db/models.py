"""Central model import registry so Alembic metadata discovers all tables."""

from app.db.base import Base
from app.modules.audit.models import AuditEvent
from app.modules.auth.models import AuthSession
from app.modules.documents.models.document import Document, DocumentPermission
from app.modules.ingestion.models import DocumentChunk, ExtractedPage, ProcessingJob
from app.modules.organizations.models import Organization, OrganizationMembership
from app.modules.users.models import OrganizationInvitation, User

__all__ = [
    "AuditEvent",
    "AuthSession",
    "Base",
    "Document",
    "DocumentChunk",
    "DocumentPermission",
    "ExtractedPage",
    "Organization",
    "OrganizationInvitation",
    "OrganizationMembership",
    "ProcessingJob",
    "User",
]
