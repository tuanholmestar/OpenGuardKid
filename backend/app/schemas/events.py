"""API schemas for event ingestion and management."""

from pydantic import BaseModel, ConfigDict, Field, conint
from typing import List, Literal, Optional
from datetime import datetime


EventType = Literal[
    "app_start",
    "app_stop",
    "domain_query",
    "blocked_app",
    "blocked_domain",
    "quota_warning",
    "locked",
    "unlock_request",
    "override_granted",
]


class EventCreateRequest(BaseModel):
    """Request schema for a single telemetry event (7-field project schema)."""

    model_config = ConfigDict(extra="forbid")

    ts: datetime
    device_id: str = Field(..., min_length=1, max_length=64)
    child_id: str = Field(..., min_length=1, max_length=64)
    type: EventType
    subject: str = Field(..., min_length=1, max_length=255)
    duration_sec: int = Field(default=0, ge=0)
    policy_id: str = Field(..., min_length=1, max_length=64)


class EventBatchRequest(BaseModel):
    """Request schema for batch event ingestion."""

    model_config = ConfigDict(extra="forbid")

    events: List[EventCreateRequest] = Field(..., max_length=1000)


class EventResponse(BaseModel):
    """Response schema for an event (7 business fields + internal id)."""

    model_config = ConfigDict(extra="ignore", from_attributes=True)

    id: int
    ts: str
    device_id: str
    child_id: str
    type: str
    subject: str
    duration_sec: int
    policy_id: str


class EventListResponse(BaseModel):
    """Response schema for a paginated list of events."""

    model_config = ConfigDict(extra="ignore")

    events: List[EventResponse]
    total: int
    page: int
    page_size: int
