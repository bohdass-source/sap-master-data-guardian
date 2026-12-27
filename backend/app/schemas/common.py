import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


class OutModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int


SortOrder = Literal["asc", "desc"]


class ErrorBody(BaseModel):
    """Body of every error response: {"error": {...}}."""

    code: str
    message: str = Field(description="German, safe to show to users")
    details: Any = None
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class UserRef(OutModel):
    id: uuid.UUID
    display_name: str


class TimelineEntry(BaseModel):
    """One audit event as shown in timelines."""

    id: int
    created_at: datetime
    actor_name: str
    action: str
    action_label: str = Field(description="German label")
    object_type: str
    object_id: str | None
    dataset_id: uuid.UUID | None
    details: dict[str, Any]
    object_name: str | None = Field(description="name of the user, data set or profile behind object_id")
    dataset_name: str | None = Field(description="also for deleted data sets, until they are purged")
    people: dict[str, str] = Field(description="display names of the user ids in details")
