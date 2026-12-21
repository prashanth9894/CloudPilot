from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProfileEdit(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    display_name: str = Field(min_length=1, max_length=120, pattern=r"^[^\x00-\x1F\x7F]+$")


class LinkedIdentity(BaseModel):
    id: UUID
    email: str
    current: bool


class SessionView(BaseModel):
    id: UUID
    created_at: datetime
    last_seen: datetime
    current: bool


class Account(BaseModel):
    display_name: str
    email: str
    csrf: str
    identities: list[LinkedIdentity]
    sessions: list[SessionView]
    fresh: bool


class BrowserState(BaseModel):
    google_enabled: bool
    account: Account | None
