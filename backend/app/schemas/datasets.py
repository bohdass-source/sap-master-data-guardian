import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.domain.catalog import FieldType, Origin
from app.domain.enums import EntityType, ImportSource, ImportStatus, ReadinessStatus, RowStatus, SnapshotKind
from app.schemas.common import ApiModel, OutModel, UserRef


class CatalogField(BaseModel):
    name: str
    label: str
    type: FieldType
    is_key: bool
    max_length: int
    reference: EntityType | None
    enum_values: list[str]
    pii: bool


class CatalogEntity(BaseModel):
    type: EntityType
    label: str
    label_plural: str
    origin: Origin
    key: str
    fields: list[CatalogField]


class SnapshotOut(OutModel):
    id: uuid.UUID
    version: int
    kind: SnapshotKind
    parent_id: uuid.UUID | None
    label: str
    record_counts: dict[EntityType, int]
    total_records: int
    created_at: datetime
    created_by: UserRef | None
    latest_run_id: uuid.UUID | None = Field(description="Latest completed assessment of this snapshot")
    latest_score: float | None = Field(description="At assessment time, without later review decisions")
    readiness_status: ReadinessStatus = Field(
        description="At assessment time; /migration/readiness includes review decisions"
    )


class DatasetOut(OutModel):
    id: uuid.UUID
    name: str
    description: str
    owner: UserRef
    is_synthetic: bool
    created_at: datetime
    latest_snapshot: SnapshotOut | None


class DatasetDetail(DatasetOut):
    snapshots: list[SnapshotOut]
    shared_with: list[UserRef]
    can_share: bool


class DatasetAccessUpdate(ApiModel):
    user_ids: list[uuid.UUID] = Field(max_length=200, description="Complete list of users with access")


class RecordsPage(BaseModel):
    """Rows of one entity group. PII columns are masked unless `unmask` is allowed and requested."""

    entity_type: EntityType
    items: list[dict[str, Any]]
    total: int
    page: int
    page_size: int
    masked_fields: list[str]


class FileIssue(BaseModel):
    code: str
    message_de: str


class RowError(BaseModel):
    field: str | None
    code: str
    message_de: str


class ImportFileOut(OutModel):
    id: uuid.UUID
    position: int
    filename: str
    file_format: str
    size_bytes: int
    entity_type: EntityType | None
    source_columns: list[str]
    column_mapping: dict[str, str | None] = Field(description="target field -> source column")
    unmapped_columns: list[str] = Field(description="source columns that are not used")
    file_errors: list[FileIssue]
    row_count: int
    valid_count: int
    rejected_count: int


class ImportJobOut(OutModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_name: str
    snapshot_id: uuid.UUID | None
    snapshot_version: int | None
    source: ImportSource
    status: ImportStatus
    created_at: datetime
    finished_at: datetime | None
    created_by: UserRef
    files: list[ImportFileOut]
    row_count: int
    valid_count: int
    rejected_count: int


class SourceRowOut(OutModel):
    row_number: int
    status: RowStatus
    raw: dict[str, Any]
    normalized: dict[str, Any] | None = Field(description="Typed values after mapping; null when rejected")
    errors: list[RowError]


class MappingUpdate(ApiModel):
    entity_type: EntityType
    column_mapping: dict[str, str | None]


class CommitRequest(ApiModel):
    accept_rejected: bool = Field(
        default=False, description="Must be true to commit when rejected rows exist (they stay excluded)"
    )
    label: str = Field(default="", max_length=200)


class AdapterImportRequest(ApiModel):
    """Import through a SAPDataSourceAdapter instead of a file upload."""

    source: Literal["synthetic_clean", "synthetic_corrupted", "mock_sap", "s4hana"]
    dataset_id: uuid.UUID | None = None
    dataset_name: str | None = Field(default=None, min_length=1, max_length=160)


class ImportSourceInfo(BaseModel):
    source: Literal["synthetic_clean", "synthetic_corrupted", "mock_sap", "s4hana"]
    label: str
    description: str
    available: bool
    reason: str | None = None
