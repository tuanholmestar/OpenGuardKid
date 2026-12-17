"""API schemas for authentication."""

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AuthRegisterRequest(BaseModel):
    """Request schema for parent registration."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=10, max_length=128)
    confirm_password: str = Field(..., min_length=10, max_length=128)
    consent_accepted: bool


class AuthLoginRequest(BaseModel):
    """Request schema for parent login."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(..., min_length=1)
    totp_code: str | None = Field(default=None, pattern=r"^\d{6}$")


class AuthLogoutRequest(BaseModel):
    """Request schema for logout (empty body)."""

    model_config = ConfigDict(extra="forbid")


class ParentResponse(BaseModel):
    """Response schema for parent information (safe fields only)."""

    model_config = ConfigDict(extra="ignore", from_attributes=True)

    id: str
    email: str
    full_name: str
    role: str


class AuthResponse(BaseModel):
    """Response schema for successful authentication."""

    model_config = ConfigDict(extra="ignore")

    user: ParentResponse
    state: dict  # DashboardState - full state returned on auth


class AuthMeResponse(BaseModel):
    """Response schema for current user endpoint."""

    model_config = ConfigDict(extra="ignore")

    user: ParentResponse | None