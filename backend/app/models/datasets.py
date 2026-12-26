import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Identity, Index, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import EntityType, ImportSource, ImportStatus, RowStatus, SnapshotKind
from app.models.base import Base, CreatedAt, UUIDPk, str_enum


class Dataset(UUIDPk, CreatedAt, Base):
    """A logical data set. Its content lives in immutable, numbered snapshots."""

    __tablename__ = "datasets"

    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    deleted_at: Mapped[datetime | None]


class DatasetAccess(Base):
    """Explicit read/work access for users other than the owner."""

    __tablename__ = "dataset_access"

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    granted_at: Mapped[datetime] = mapped_column(server_default=func.now())


class DatasetSnapshot(UUIDPk, CreatedAt, Base):
    __tablename__ = "dataset_snapshots"
    __table_args__ = (UniqueConstraint("dataset_id", "version"),)

    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"))
    version: Mapped[int]
    kind: Mapped[SnapshotKind] = mapped_column(str_enum(SnapshotKind))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("dataset_snapshots.id", ondelete="SET NULL")
    )
    label: Mapped[str] = mapped_column(String(200), default="")
    record_counts: Mapped[dict[str, Any]] = mapped_column(default=dict)  # entity type -> rows
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    dataset: Mapped[Dataset] = relationship()


class ImportJob(UUIDPk, CreatedAt, Base):
    __tablename__ = "import_jobs"

    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("dataset_snapshots.id", ondelete="SET NULL")
    )
    source: Mapped[ImportSource] = mapped_column(str_enum(ImportSource))
    status: Mapped[ImportStatus] = mapped_column(str_enum(ImportStatus))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    finished_at: Mapped[datetime | None]

    dataset: Mapped[Dataset] = relationship()
    files: Mapped[list["ImportFile"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="ImportFile.position"
    )


class ImportFile(UUIDPk, Base):
    __tablename__ = "import_files"
    __table_args__ = (UniqueConstraint("job_id", "position"),)

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("import_jobs.id", ondelete="CASCADE"))
    position: Mapped[int]
    filename: Mapped[str] = mapped_column(String(255))
    file_format: Mapped[str] = mapped_column(String(10))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[EntityType | None] = mapped_column(str_enum(EntityType))
    source_columns: Mapped[list[Any]] = mapped_column(default=list)
    column_mapping: Mapped[dict[str, Any]] = mapped_column(default=dict)  # target field -> source column
    file_errors: Mapped[list[Any]] = mapped_column(default=list)  # [{code, message_de}]
    row_count: Mapped[int] = mapped_column(default=0)
    valid_count: Mapped[int] = mapped_column(default=0)
    rejected_count: Mapped[int] = mapped_column(default=0)

    job: Mapped[ImportJob] = relationship(back_populates="files")


class SourceRecord(Base):
    """Staging row: the raw values exactly as delivered plus the staging verdict."""

    __tablename__ = "source_records"
    __table_args__ = (Index("ix_source_records_file_status_row", "file_id", "status", "row_number"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("import_files.id", ondelete="CASCADE"))
    row_number: Mapped[int]
    raw: Mapped[dict[str, Any]]
    status: Mapped[RowStatus] = mapped_column(str_enum(RowStatus))
    errors: Mapped[list[Any]] = mapped_column(default=list)  # [{field, code, message_de}]
