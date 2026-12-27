"""API schemas for policy management."""

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, List, Any, Literal
from datetime import datetime


# Enums for validation
AppGroup = Literal["Học tập", "Trò chơi", "Giải trí", "Khác", "study", "games", "entertainment", "other"]


class GroupLimitsSchema(BaseModel):
    """Schema for policy group limits."""

    model_config = ConfigDict(extra="forbid")

    study_unlimited: bool
    study_min: int = Field(ge=0, le=720)
    games_min: int = Field(ge=0, le=720)
    entertainment_min: int = Field(ge=0, le=720)


class AppRuleSchema(BaseModel):
    """Schema for app rule in policy."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    process_name: str = Field(min_length=1, max_length=120)
    sha256: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    group: AppGroup
    blocked: bool


class PolicyCreateRequest(BaseModel):
    """Request schema for creating a policy."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="Default Policy", min_length=1, max_length=120)
    weekday_limit_min: int = Field(default=90, ge=15, le=720)
    weekend_limit_min: int = Field(default=150, ge=15, le=720)
    group_limits: GroupLimitsSchema
    schedule_matrix: List[List[int]] = Field(default_factory=list)
    app_rules: List[AppRuleSchema] = Field(default_factory=list)
    blocked_web_categories: List[str] = Field(default_factory=list)
    blocked_domains: List[str] = Field(default_factory=list)
    allowed_domains: List[str] = Field(default_factory=list)
    safe_search_enabled: bool = Field(default=True)


class PolicyUpdateRequest(BaseModel):
    """Request schema for updating a policy."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    weekday_limit_min: Optional[int] = Field(default=None, ge=15, le=720)
    weekend_limit_min: Optional[int] = Field(default=None, ge=15, le=720)
    group_limits: Optional[GroupLimitsSchema] = None
    schedule_matrix: Optional[List[List[int]]] = None
    app_rules: Optional[List[AppRuleSchema]] = None
    blocked_web_categories: Optional[List[str]] = None
    blocked_domains: Optional[List[str]] = None
    allowed_domains: Optional[List[str]] = None
    safe_search_enabled: Optional[bool] = None


class PolicyResponse(BaseModel):
    """Response schema for policy information."""

    model_config = ConfigDict(extra="ignore", from_attributes=True)

    id: str
    child_id: str
    name: str
    version: int
    is_active: bool
    weekday_limit_min: int
    weekend_limit_min: int
    group_limits: dict
    schedule_matrix: List[List[int]]
    app_rules: List[dict]
    blocked_web_categories: List[str]
    blocked_domains: List[str]
    allowed_domains: List[str]
    safe_search_enabled: bool
    created_by_parent_id: Optional[str]
    created_at: str


class PolicyListResponse(BaseModel):
    """Response schema for list of policies."""

    model_config = ConfigDict(extra="ignore")

    policies: List[PolicyResponse]


class PolicyActivateRequest(BaseModel):
    """Request schema for activating a policy."""

    model_config = ConfigDict(extra="forbid")

    policy_id: str


class PolicyActivateResponse(BaseModel):
    """Response schema for policy activation."""

    model_config = ConfigDict(extra="ignore")

    policy_version: int
    state: dict


class ActivePolicyResponse(BaseModel):
    """Response schema for getting active policy (for Agent)."""

    model_config = ConfigDict(extra="ignore")

    policy: PolicyResponse
    policy_version: int
    signature: Optional[str] = None
    signature_algorithm: Optional[str] = None
    key_id: Optional[str] = None
    hmac_signature: Optional[str] = None
    hmac_algorithm: Optional[str] = None


class PolicyIntegrityResponse(BaseModel):
    """Response schema for policy integrity check."""

    model_config = ConfigDict(extra="ignore")

    policy_id: str
    version: int
    checksum: str
    algorithm: str
    signature: Optional[str] = None
    signature_algorithm: Optional[str] = None
    key_id: Optional[str] = None
    hmac_signature: Optional[str] = None
    hmac_algorithm: Optional[str] = None


class AgentPolicyResponse(BaseModel):
    """Response schema for Agent policy download (GET /api/agent/policy)."""

    model_config = ConfigDict(extra="ignore")

    policy: PolicyResponse
    policy_version: int
    checksum: str
    signature: str
    signature_algorithm: str
    key_id: Optional[str] = None

