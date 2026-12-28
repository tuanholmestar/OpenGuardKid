"""API schemas for audit log."""

from pydantic import BaseModel, ConfigDict
from typing import Optional, List, Any
from datetime import datetime


class AuditLogResponse(BaseModel):
    """Response schema for audit log entry."""

    model_config = ConfigDict(extra="ignore")

    id: int
    parent_id: str
    child_id: Optional[str]
    actor: str
    action: str
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    target: Optional[str] = None
    old_value: Optional[dict] = None
    new_value: Optional[dict] = None
    ip_address: Optional[str]
    created_at: Optional[str] = None


class AuditLogListResponse(BaseModel):
    """Response schema for list of audit logs."""

    model_config = ConfigDict(extra="ignore")

    logs: List[AuditLogResponse]
    total: int
    page: int
    page_size: int


class AuditLogFilter(BaseModel):
    """Filter schema for audit log queries."""

    model_config = ConfigDict(extra="forbid")

    action: Optional[str] = None
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    child_id: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    page: int = 1
    page_size: int = 50


# Action constants for consistency
class AuditAction:
    CHILD_CREATED = "child_created"
    CHILD_DELETED = "child_deleted"
    DEVICE_CREATED = "device_created"
    DEVICE_DELETED = "device_deleted"
    DEVICE_PAIRED = "device_paired"
    DEVICE_REVOKED = "device_revoked"
    DEVICE_COMMAND = "device_command"
    POLICY_CREATED = "policy_created"
    POLICY_UPDATED = "policy_updated"
    POLICY_ACTIVATED = "policy_activated"
    PAIRING_GENERATED = "pairing_generated"
    PAIRING_VERIFIED = "pairing_verified"
    EVENT_INGESTED = "event_ingested"
    COMMAND_ISSUED = "command_issued"
    COMMAND_ACKNOWLEDGED = "command_acknowledged"
    PARENT_LOGIN = "parent_login"
    PARENT_LOGOUT = "parent_logout"
    PARENT_REGISTERED = "parent_registered"
    DELETE_CHILD_DATA = "delete_child_data"
    LEGAL_UNINSTALL_CONFIRMED = "legal_uninstall_confirmed"
    PROVISION_CHILD_VIEW = "provision_child_view"
    REVOKE_CHILD_VIEW = "revoke_child_view"
    APP_GROUP_CREATED = "app_group_created"
    APP_GROUP_UPDATED = "app_group_updated"
    APP_GROUP_DELETED = "app_group_deleted"
    APP_GROUP_ARCHIVED = "app_group_archived"
    REWARD_TASK_CREATED = "reward_task_created"
    REWARD_TASK_SUBMITTED = "reward_task_submitted"
    REWARD_TASK_APPROVED = "reward_task_approved"
    REWARD_TASK_REJECTED = "reward_task_rejected"
    TOTP_ENABLED = "totp_enabled"
    TOTP_DISABLED = "totp_disabled"
    TOTP_RECOVERY_USED = "totp_recovery_used"

