"""API schemas for device management."""

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal, Optional
from datetime import datetime

CommandType = Literal["lock", "unlock", "bonus_15m", "pause_2h", "wipe_cache"]


class DeviceCreateRequest(BaseModel):
    """Request schema for creating/registering a device."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=100)
    os_version: Optional[str] = Field(default=None, max_length=80)
    agent_version: Optional[str] = Field(default=None, max_length=40)


class DeviceUpdateRequest(BaseModel):
    """Request schema for updating a device."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    os_version: Optional[str] = Field(default=None, max_length=80)
    agent_version: Optional[str] = Field(default=None, max_length=40)


class DeviceResponse(BaseModel):
    """Response schema for device information (safe fields only)."""

    model_config = ConfigDict(extra="ignore", from_attributes=True)

    id: str
    child_id: str
    name: str
    os_version: Optional[str]
    agent_version: Optional[str]
    ip_address: Optional[str]
    is_locked: bool
    lock_message: Optional[str]
    paused_until: Optional[str]
    last_seen_at: Optional[str]
    applied_policy_version: int
    pending_data_wipe_at: Optional[str]
    data_wipe_completed_at: Optional[str] = None
    created_at: str
    updated_at: str


class DeviceListResponse(BaseModel):
    """Response schema for list of devices."""

    model_config = ConfigDict(extra="ignore")

    devices: list[DeviceResponse]


class DeviceStatusResponse(BaseModel):
    """Response schema for device status (includes additional fields for dashboard)."""

    model_config = ConfigDict(extra="ignore", from_attributes=True)

    id: str
    name: str
    os: Optional[str]
    online: bool
    is_locked: bool
    paused_until: Optional[str]
    lock_message: Optional[str]
    agent_version: Optional[str]
    last_sync: Optional[str]
    last_sync_epoch: Optional[int]
    policy_version: int
    ip_address: Optional[str]


class DeviceCommandRequest(BaseModel):
    """Request schema for sending commands to a device."""

    model_config = ConfigDict(extra="forbid")

    child_id: str
    command: CommandType
    message: Optional[str] = Field(default=None, max_length=255)


class DeviceCommandResponse(BaseModel):
    """Response schema for device command."""

    model_config = ConfigDict(extra="ignore")

    feedback_title: str
    feedback_detail: str
    state: dict


class LegalUninstallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(..., min_length=10, max_length=128)

