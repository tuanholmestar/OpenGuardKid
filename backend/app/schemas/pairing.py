"""API schemas for device pairing."""

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional


class PairingGenerateRequest(BaseModel):
    """Request schema for generating a pairing code."""

    model_config = ConfigDict(extra="forbid")

    child_id: str = Field(..., min_length=1, max_length=64)
    device_name: str = Field(..., min_length=1, max_length=100)


class PairingGenerateResponse(BaseModel):
    """Response schema for pairing code generation."""

    model_config = ConfigDict(extra="ignore")

    code: str = Field(..., pattern=r"^[A-Z0-9]{8}$")
    expires_in_seconds: int
    child_name: str
    device_name: str
    state: dict


class PairingVerifyRequest(BaseModel):
    """Request schema for verifying a pairing code (Agent calls this)."""

    model_config = ConfigDict(extra="forbid")

    child_id: str = Field(..., min_length=1, max_length=64)
    code: str = Field(..., pattern=r"^[A-Z0-9]{8}$")


class PairingVerifyResponse(BaseModel):
    """Response schema for pairing code verification."""

    model_config = ConfigDict(extra="ignore")

    device: dict
    device_token: str
    refresh_token: Optional[str] = None
    access_token_expires_in: int = 15 * 60
    state: dict


class PairingRefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(..., min_length=1, max_length=64)
    refresh_token: str = Field(..., min_length=32, max_length=512)


class PairingRefreshResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    device_id: str
    device_token: str
    refresh_token: str
    access_token_expires_in: int = 15 * 60

