"""Pydantic v2 schemas for App Group Budgets (F1)."""

from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

_DISALLOWED_APP_ID_RE = re.compile(r"[\x00-\x1f/\\]|://")


def normalize_app_identifier(value: str) -> str:
    """Normalize and validate an application identifier (process name or 64-hex SHA-256)."""
    cleaned = value.strip().lower()
    if not cleaned:
        raise ValueError("app_identifier must not be empty")
    if len(cleaned) > 128:
        raise ValueError("app_identifier must be at most 128 characters")
    if _DISALLOWED_APP_ID_RE.search(cleaned):
        raise ValueError(
            "app_identifier must be a bare process name (e.g. 'steam.exe') or 64-hex SHA-256"
        )
    return cleaned


class AppGroupItemInput(BaseModel):
    """Input schema for an item inside an AppGroup."""

    model_config = ConfigDict(extra="forbid")

    app_identifier: str = Field(..., min_length=1, max_length=128)
    display_name: Optional[str] = Field(default=None, max_length=100)

    @field_validator("app_identifier")
    @classmethod
    def _validate_app_identifier(cls, value: str) -> str:
        return normalize_app_identifier(value)

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AppGroupCreateRequest(BaseModel):
    """Request schema for creating a per-child App Group."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=80)
    description: Optional[str] = Field(default=None, max_length=255)
    daily_limit_min: Optional[int] = Field(default=None, ge=5, le=720)
    items: list[AppGroupItemInput] = Field(default_factory=list, max_length=200)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Group name must not be empty")
        return cleaned

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AppGroupUpdateRequest(BaseModel):
    """Request schema for updating an App Group.

    Explicitly sending ``daily_limit_min: null`` sets the group to unlimited.
    """

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    description: Optional[str] = Field(default=None, max_length=255)
    daily_limit_min: Optional[int] = Field(default=None, ge=5, le=720)
    is_archived: Optional[bool] = None
    items: Optional[list[AppGroupItemInput]] = Field(default=None, max_length=200)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Group name must not be empty")
        return cleaned

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AppGroupItemResponse(BaseModel):
    """Response schema for an AppGroup item."""

    model_config = ConfigDict(extra="ignore")

    id: str
    app_identifier: str
    display_name: Optional[str] = None


class AppGroupResponse(BaseModel):
    """Response schema for an AppGroup."""

    model_config = ConfigDict(extra="ignore")

    id: str
    child_id: str
    name: str
    description: Optional[str] = None
    daily_limit_min: Optional[int] = None
    is_archived: bool
    items: list[AppGroupItemResponse]
    created_at: str
    updated_at: str


class AppGroupListResponse(BaseModel):
    """Response schema for listing AppGroups."""

    model_config = ConfigDict(extra="ignore")

    groups: list[AppGroupResponse]


class AppGroupDeleteResponse(BaseModel):
    """Response schema for archiving or deleting an AppGroup."""

    model_config = ConfigDict(extra="ignore")

    id: str
    archived: bool
    deleted: bool


class AppGroupUsageEntry(BaseModel):
    """Daily usage status for a single active AppGroup."""

    model_config = ConfigDict(extra="ignore")

    group_id: str
    name: str
    daily_limit_min: Optional[int] = None
    used_min: float
    remaining_min: Optional[float] = None
    exceeded: bool


class AppGroupUsageResponse(BaseModel):
    """Daily usage breakdown across all active AppGroups for a child."""

    model_config = ConfigDict(extra="ignore")

    child_id: str
    date: str
    groups: list[AppGroupUsageEntry]


class AgentAppGroupItem(BaseModel):
    """Minimal AppGroup item sent to Windows Agent."""

    model_config = ConfigDict(extra="ignore")

    app_identifier: str
    display_name: Optional[str] = None


class AgentAppGroup(BaseModel):
    """Active AppGroup sent to Windows Agent for local enforcement."""

    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    daily_limit_min: Optional[int] = None
    items: list[AgentAppGroupItem]


class AgentAppGroupsResponse(BaseModel):
    """Response schema for GET /api/agent/app-groups."""

    model_config = ConfigDict(extra="ignore")

    child_id: str
    groups: list[AgentAppGroup]
