import uuid
from datetime import datetime
from typing import Any

from pydantic import Field

from app.domain.enums import EntityType, MappingStatus, ReportFormat, ReportType
from app.schemas.common import ApiModel, OutModel, UserRef

EXPORT_NOTICE = "Prepared Data Quality Export — Not a Certified SAP Migration Template"


class ReportRequest(ApiModel):
    report_type: ReportType
    report_format: ReportFormat
    run_id: uuid.UUID | None = Field(default=None, description="for quality and issue reports")
    snapshot_id: uuid.UUID | None = Field(default=None, description="for data exports and mapping reports")
    mapping_profile_id: uuid.UUID | None = None
    entity_types: list[EntityType] | None = Field(default=None, description="data export scope, default all")
    only_open: bool = Field(default=False, description="issue report: open and in-review issues only")
    include_pii: bool = Field(default=False, description="data export: write personal data unmasked")


class ReportOut(OutModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_name: str
    snapshot_version: int
    run_id: uuid.UUID | None
    report_type: ReportType
    report_format: ReportFormat
    filename: str
    size_bytes: int
    sha256: str
    parameters: dict[str, Any]
    created_at: datetime
    created_by: UserRef


class MappingEntry(ApiModel):
    entity_type: EntityType
    source_field: str
    target_object: str = Field(default="", max_length=120, description="customer-specific, free text")
    target_field: str = Field(default="", max_length=120)
    transformation: str = Field(default="", max_length=500)
    status: MappingStatus = MappingStatus.UNMAPPED
    note: str = Field(default="", max_length=1000)


class MappingProfileOut(OutModel):
    id: uuid.UUID
    code: str
    name_de: str
    description_de: str
    entries: list[MappingEntry]
    status_counts: dict[MappingStatus, int]
    updated_at: datetime | None


class MappingProfileUpdate(ApiModel):
    name_de: str | None = Field(default=None, min_length=1, max_length=160)
    description_de: str | None = Field(default=None, max_length=4000)
    entries: list[MappingEntry] | None = Field(default=None, max_length=500)
