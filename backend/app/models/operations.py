import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Identity, Index, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.domain.enums import AIProvider, ReportFormat, ReportType
from app.models.base import Base, CreatedAt, UUIDPk, str_enum


class AuditEvent(CreatedAt, Base):
    """Append-only (a database trigger rejects UPDATE and DELETE).

    Object ids are stored without foreign keys, so the trail survives a data purge. Never put
    master data values or secrets into `details`.
    """

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_object", "object_type", "object_id"),
        Index("ix_audit_events_dataset_created", "dataset_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    actor_id: Mapped[uuid.UUID | None]
    actor_name: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(60), index=True)
    object_type: Mapped[str] = mapped_column(String(40))
    object_id: Mapped[str | None] = mapped_column(String(60))
    dataset_id: Mapped[uuid.UUID | None]
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)


class MappingProfile(UUIDPk, CreatedAt, Base):
    __tablename__ = "mapping_profiles"

    code: Mapped[str] = mapped_column(String(60), unique=True)
    name_de: Mapped[str] = mapped_column(String(160))
    description_de: Mapped[str] = mapped_column(Text)
    # Validated by app.schemas.mappings.MappingEntry
    entries: Mapped[list[Any]]
    updated_at: Mapped[datetime | None]


class Report(UUIDPk, CreatedAt, Base):
    __tablename__ = "reports"

    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("assessment_runs.id", ondelete="CASCADE"))
    snapshot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_snapshots.id", ondelete="CASCADE"))
    report_type: Mapped[ReportType] = mapped_column(str_enum(ReportType))
    report_format: Mapped[ReportFormat] = mapped_column(str_enum(ReportFormat))
    filename: Mapped[str] = mapped_column(String(200))
    media_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    parameters: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary))


class AIGeneration(UUIDPk, CreatedAt, Base):
    """Audit metadata of generated texts. Prompts are stored as a hash only."""

    __tablename__ = "ai_generations"

    kind: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[uuid.UUID]
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    provider: Mapped[AIProvider] = mapped_column(str_enum(AIProvider))
    model: Mapped[str] = mapped_column(String(120))
    prompt_sha256: Mapped[str] = mapped_column(String(64))
    masked_fields: Mapped[list[Any]] = mapped_column(default=list)
    fallback_reason: Mapped[str | None] = mapped_column(String(200))
    duration_ms: Mapped[int]
