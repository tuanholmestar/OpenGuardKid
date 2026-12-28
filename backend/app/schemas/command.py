"""API schemas for device command management."""

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, List, Any, Literal
from datetime import datetime


CommandType = Literal["lock", "unlock", "bonus_15m", "pause_2h", "wipe_cache"]
CommandStatus = Literal["pending", "acknowledged", "expired", "rejected"]


class CommandCreateRequest(BaseModel):
    """Request schema for issuing a command to a device."""

    model_config = ConfigDict(extra="forbid")

    child_id: str = Field(..., min_length=1, max_length=64)
    command: CommandType = Field(..., pattern="^(lock|unlock|bonus_15m|pause_2h|wipe_cache)$")
    message: Optional[str] = Field(default=None, max_length=255)


class CommandResponse(BaseModel):
    """Response schema for a device command."""

    model_config = ConfigDict(extra="ignore", from_attributes=True)

    id: str
    device_id: str
    command_type: str
    status: str
    parameters: dict
    issued_by: Optional[str]
    expires_at: Optional[str]
    acknowledged_at: Optional[str]
    created_at: str


class CommandListResponse(BaseModel):
    """Response schema for a list of commands."""

    model_config = ConfigDict(extra="ignore")

    commands: List[CommandResponse]
    total: int
    page: int
    page_size: int


class CommandAckResponse(BaseModel):
    """Response schema for acknowledging a command."""

    model_config = ConfigDict(extra="ignore")

    id: str
    status: str
    acknowledged_at: Optional[str]
