"""API schemas for device heartbeat."""

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, Literal
from datetime import datetime


class HeartbeatRequest(BaseModel):
    """Request schema for device heartbeat."""

    model_config = ConfigDict(extra="forbid")

    # Device status
    is_locked: Optional[bool] = None
    lock_message: Optional[str] = Field(default=None, max_length=255)
    paused_until: Optional[datetime] = None
    
    # Quota usage (optional, if agent tracks it)
    used_today_min: Optional[int] = Field(default=None, ge=0)
    
    # Policy version currently applied
    policy_version: int = Field(default=0, ge=0)
    
    # Agent info
    agent_version: Optional[str] = Field(default=None, max_length=40)
    os_version: Optional[str] = Field(default=None, max_length=80)
    ip_address: Optional[str] = Field(default=None, max_length=45)
    data_wipe_completed_at: Optional[datetime] = None


class HeartbeatResponse(BaseModel):
    """Response schema for device heartbeat."""

    model_config = ConfigDict(extra="ignore")

    # Policy version for agent to check
    policy_version: int
    
    # Whether policy has been updated
    policy_updated: bool
    
    # Commands from server (for long-polling)
    commands: list[dict] = []
    
    # Server timestamp
    server_time: str
    pending_data_wipe_at: Optional[str] = None
    paused_until: Optional[datetime] = None

