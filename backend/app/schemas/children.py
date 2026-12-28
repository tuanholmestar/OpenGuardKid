"""API schemas for children management."""

from pydantic import BaseModel, ConfigDict, EmailStr, Field
from typing import Optional


class ChildCreateRequest(BaseModel):
    """Request schema for creating a child."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=100)
    age: Optional[int] = Field(default=None, ge=1, le=18)


class ChildUpdateRequest(BaseModel):
    """Request schema for updating a child."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    age: Optional[int] = Field(default=None, ge=1, le=18)


class ChildResponse(BaseModel):
    """Response schema for child information."""

    model_config = ConfigDict(extra="ignore", from_attributes=True)

    id: str
    parent_id: str
    name: str
    age: Optional[int]
    bonus_today_min: int
    bonus_date: Optional[str]
    created_at: str
    updated_at: str


class ChildListResponse(BaseModel):
    """Response schema for list of children."""

    model_config = ConfigDict(extra="ignore")

    children: list[ChildResponse]


class ChildViewCreateRequest(BaseModel):
    """Request schema for provisioning a delegated child-view account.

    Extra fields (such as ``role`` or ``parent_id``) are deliberately ignored so
    clients cannot escalate privileges or bind to another parent/child.
    """

    model_config = ConfigDict(extra="ignore")

    email: EmailStr
    password: str = Field(..., min_length=10, max_length=128)
    full_name: Optional[str] = Field(default=None, max_length=120)


class ChildViewAccountResponse(BaseModel):
    """Response schema for a delegated child-view account (never exposes password_hash)."""

    model_config = ConfigDict(extra="ignore")

    id: str
    email: str
    full_name: str
    role: str
    child_id: str
    is_active: bool
    created_at: str


class ChildViewListResponse(BaseModel):
    """Response schema for listing child-view accounts bound to a child."""

    model_config = ConfigDict(extra="ignore")

    accounts: list[ChildViewAccountResponse]


class ChildViewRevokeResponse(BaseModel):
    """Response schema for revoking a child-view account."""

    model_config = ConfigDict(extra="ignore")

    revoked: bool
    account_id: str
