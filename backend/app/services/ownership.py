"""Ownership validation service for parent-child-device hierarchy."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Child, Device, Parent


class OwnershipError(Exception):
    """Raised when ownership validation fails."""
    def __init__(self, message: str = "Resource not found or access denied"):
        self.message = message
        super().__init__(self.message)


def _actor_child_view_scope(db: Session, parent_id: str) -> tuple[str, str | None]:
    """Return (role, assigned_child_id) for a parent actor.

    child-view actors are scoped to a single assigned child via
    ``child_view_child_id``; parent/admin actors use normal ownership.
    """
    parent = db.get(Parent, parent_id)
    if parent is None:
        return "parent", None
    role = getattr(parent, "role", "parent")
    scoped = getattr(parent, "child_view_child_id", None) if role == "child-view" else None
    return role, scoped


def get_child_for_parent(db: Session, child_id: str, parent_id: str) -> Child:
    """Verify a child exists and is accessible by the actor.

    child-view actors may only access their single assigned child
    (``child_view_child_id``), even if the account is not the owning parent.
    parent/admin actors must own the child (no admin ownership bypass).
    """
    role, scoped_child_id = _actor_child_view_scope(db, parent_id)
    if role == "child-view":
        child = db.execute(
            select(Child).where(Child.id == child_id, Child.id == scoped_child_id)
        ).scalar_one_or_none()
        if not child:
            raise OwnershipError("Child not found or access denied")
        return child

    child = db.execute(
        select(Child).where(Child.id == child_id, Child.parent_id == parent_id)
    ).scalar_one_or_none()

    if not child:
        raise OwnershipError("Child not found or access denied")

    return child


def get_device_for_parent(db: Session, device_id: str, parent_id: str) -> Device:
    """Verify a device is accessible by the actor through one of their children.

    child-view actors may only access devices of their single assigned child.
    parent/admin actors must own the device through a child they own.
    """
    role, scoped_child_id = _actor_child_view_scope(db, parent_id)
    if role == "child-view":
        device = db.execute(
            select(Device)
            .join(Child, Device.child_id == Child.id)
            .where(Device.id == device_id, Child.id == scoped_child_id)
        ).scalar_one_or_none()
        if not device:
            raise OwnershipError("Device not found or access denied")
        return device

    device = db.execute(
        select(Device)
        .join(Child, Device.child_id == Child.id)
        .where(Device.id == device_id, Child.parent_id == parent_id)
    ).scalar_one_or_none()

    if not device:
        raise OwnershipError("Device not found or access denied")

    return device


def get_child_optional(db: Session, child_id: str, parent_id: str) -> Child | None:
    """
    Get a child if it exists and belongs to the parent, otherwise return None.
    Useful for endpoints that need conditional logic.
    
    Args:
        db: Database session
        child_id: ID of the child to retrieve
        parent_id: ID of the authenticated parent
        
    Returns:
        Child object if found and owned by parent, otherwise None
    """
    return db.execute(
        select(Child).where(Child.id == child_id, Child.parent_id == parent_id)
    ).scalar_one_or_none()


def get_device_optional(db: Session, device_id: str, parent_id: str) -> Device | None:
    """
    Get a device if it exists and belongs to a child of the parent, otherwise return None.
    
    Args:
        db: Database session
        device_id: ID of the device to retrieve
        parent_id: ID of the authenticated parent
        
    Returns:
        Device object if found and owned by parent, otherwise None
    """
    return db.execute(
        select(Device)
        .join(Child, Device.child_id == Child.id)
        .where(Device.id == device_id, Child.parent_id == parent_id)
    ).scalar_one_or_none()


def get_devices_for_parent(db: Session, parent_id: str) -> list[Device]:
    """
    Get all devices belonging to children of the given parent.
    
    Args:
        db: Database session
        parent_id: ID of the authenticated parent
        
    Returns:
        List of Device objects owned by parent (through children)
    """
    return db.execute(
        select(Device)
        .join(Child, Device.child_id == Child.id)
        .where(Child.parent_id == parent_id)
        .order_by(Device.created_at.desc())
    ).scalars().all()