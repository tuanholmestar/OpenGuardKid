"""API schemas for children management."""

from pydantic import BaseModel, ConfigDict, EmailStr, Field
from typing import Optional


class ChildCreateRequest(BaseModel):
    """Request schema for creating a child."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=100)
    age: Optional[int] = Field(default=None, ge=1, le=18)


class ChildViewProvisionRequest(BaseModel):
    """Request schema for provisioning a child-view identity."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(..., min_length=10, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=120)


class ChildViewProvisionResponse(BaseModel):
    """Response schema for child-view provisioning (no secrets)."""

    model_config = ConfigDict(extra="ignore")

    id: str
    email: str
    role: str
    child_id: str
    parent_id: str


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
