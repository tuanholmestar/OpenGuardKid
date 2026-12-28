"""Pydantic v2 schemas for Reward Tasks (F1)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RewardTaskCreateRequest(BaseModel):
    """Request schema for parent creating a reward task."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=2000)
    reward_minutes: int = Field(..., ge=5, le=120)
    due_at: Optional[datetime] = None

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Task title must not be empty")
        return cleaned

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class RewardTaskSubmitRequest(BaseModel):
    """Request schema for child-view or parent submitting a completed task.

    Extra fields (such as ``reward_minutes`` or ``status``) are deliberately ignored so
    clients can never tamper with the server-assigned reward minutes or approval state.
    """

    model_config = ConfigDict(extra="ignore")

    child_note: Optional[str] = Field(default=None, max_length=500)

    @field_validator("child_note")
    @classmethod
    def _clean_child_note(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class RewardTaskReviewRequest(BaseModel):
    """Request schema for parent approving or rejecting a submitted reward task."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    parent_note: Optional[str] = Field(default=None, max_length=500)

    @field_validator("parent_note")
    @classmethod
    def _clean_parent_note(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class RewardTaskResponse(BaseModel):
    """Response schema for a RewardTask."""

    model_config = ConfigDict(extra="ignore")

    id: str
    child_id: str
    parent_id: str
    title: str
    description: Optional[str] = None
    reward_minutes: int
    due_at: Optional[str] = None
    status: str
    child_note: Optional[str] = None
    parent_note: Optional[str] = None
    submitted_at: Optional[str] = None
    resolved_at: Optional[str] = None
    credited_at: Optional[str] = None
    created_at: str
    updated_at: str


class RewardTaskListResponse(BaseModel):
    """Response schema for listing reward tasks."""

    model_config = ConfigDict(extra="ignore")

    tasks: list[RewardTaskResponse]
