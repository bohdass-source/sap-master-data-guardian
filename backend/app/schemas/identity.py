import uuid
from datetime import datetime

from pydantic import Field

from app.core.security import MIN_PASSWORD_LENGTH
from app.domain.enums import Role
from app.domain.permissions import Permission
from app.schemas.common import ApiModel, OutModel


class LoginRequest(ApiModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class SessionInfo(OutModel):
    id: uuid.UUID
    username: str
    display_name: str
    role: Role
    permissions: list[Permission]
    is_demo: bool
    csrf_token: str = Field(description="Send as X-CSRF-Token with every non-GET request")
    expires_at: datetime


class UserOut(OutModel):
    id: uuid.UUID
    username: str
    display_name: str
    role: Role
    is_active: bool
    is_demo: bool
    created_at: datetime


class UserCreate(ApiModel):
    username: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{2,79}$")
    display_name: str = Field(min_length=1, max_length=120)
    role: Role
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=200)


class UserUpdate(ApiModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: Role | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=MIN_PASSWORD_LENGTH, max_length=200)
