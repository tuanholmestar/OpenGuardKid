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
    totp_code: str | None = Field(default=None, min_length=1, max_length=32)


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
    totp_enabled: bool = False


class AuthResponse(BaseModel):
    """Response schema for successful authentication."""

    model_config = ConfigDict(extra="ignore")

    user: ParentResponse
    state: dict  # DashboardState - full state returned on auth


class AuthMeResponse(BaseModel):
    """Response schema for current user endpoint."""

    model_config = ConfigDict(extra="ignore")

    user: ParentResponse | None


class TotpEnrollResponse(BaseModel):
    """Response schema for starting TOTP 2FA enrollment."""

    model_config = ConfigDict(extra="ignore")

    secret: str
    otpauth_uri: str


class TotpVerifyRequest(BaseModel):
    """Request schema for verifying TOTP enrollment."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=6, max_length=12)


class TotpVerifyResponse(BaseModel):
    """Response schema returned ONCE upon enabling TOTP 2FA."""

    model_config = ConfigDict(extra="ignore")

    enabled: bool
    recovery_codes: list[str]


class TotpDisableRequest(BaseModel):
    """Request schema for disabling TOTP 2FA (requires password + TOTP/recovery code)."""

    model_config = ConfigDict(extra="forbid")

    password: str = Field(..., min_length=1, max_length=128)
    code: str = Field(..., min_length=1, max_length=32)


class TotpDisableResponse(BaseModel):
    """Response schema for disabling TOTP 2FA."""

    model_config = ConfigDict(extra="ignore")

    enabled: bool


class TotpStatusResponse(BaseModel):
    """Response schema for current 2FA status."""

    model_config = ConfigDict(extra="ignore")

    enabled: bool
    recovery_codes_remaining: int