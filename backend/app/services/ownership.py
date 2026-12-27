"""Ownership validation service for parent-child-device hierarchy."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Child, Device, Parent


class OwnershipError(Exception):
    """Raised when ownership validation fails."""
    def __init__(self, message: str = "Resource not found or access denied"):
        self.message = message
        super().__init__(self.message)


def get_child_for_parent(db: Session, child_id: str, parent_id: str) -> Child:
    """
    Verify a child exists and belongs to the given parent.
    
    Args:
        db: Database session
        child_id: ID of the child to retrieve
        parent_id: ID of the authenticated parent
        
    Returns:
        Child object if found and owned by parent
        
    Raises:
        OwnershipError: If child not found or not owned by parent
    """
    child = db.execute(
        select(Child).where(Child.id == child_id, Child.parent_id == parent_id)
    ).scalar_one_or_none()
    
    if not child:
        raise OwnershipError("Child not found or access denied")
    
    return child


def get_device_for_parent(db: Session, device_id: str, parent_id: str) -> Device:
    """
    Verify a device exists and belongs to a child of the given parent.
    
    Args:
        db: Database session
        device_id: ID of the device to retrieve
        parent_id: ID of the authenticated parent
        
    Returns:
        Device object if found and owned by parent (through child)
        
    Raises:
        OwnershipError: If device not found or not owned by parent
    """
    device = db.execute(
        select(Device)
        .join(Child, Device.child_id == Child.id)
        .where(Device.id == device_id, Child.parent_id == parent_id)
    ).scalar_one_or_none()
    
    if not device:
        raise OwnershipError("Device not found or access denied")
    
    return device


def _role(parent: Parent) -> str:
    return getattr(parent, "role", "parent")


def get_child_for_actor(db: Session, child_id: str, parent: Parent) -> Child:
    """Return a child visible to the authenticated actor.

    ``child-view`` accounts are scoped to exactly one child through
    ``child_view_child_id``; every other role must own the child.
    """
    if _role(parent) == "child-view":
        assigned = parent.child_view_child_id
        if not assigned or assigned != child_id:
            raise OwnershipError("Child not found or access denied")
        child = db.get(Child, child_id)
        if child is None:
            raise OwnershipError("Child not found or access denied")
        return child
    return get_child_for_parent(db, child_id, parent.id)


def get_device_for_actor(db: Session, device_id: str, parent: Parent) -> Device:
    """Return a device visible to the authenticated actor through its child."""
    if _role(parent) == "child-view":
        assigned = parent.child_view_child_id
        if not assigned:
            raise OwnershipError("Device not found or access denied")
        device = db.get(Device, device_id)
        if device is None or device.child_id != assigned:
            raise OwnershipError("Device not found or access denied")
        return device
    return get_device_for_parent(db, device_id, parent.id)


def get_children_for_actor(db: Session, parent: Parent) -> list[Child]:
    """Return children visible to the authenticated actor."""
    if _role(parent) == "child-view":
        assigned = parent.child_view_child_id
        if not assigned:
            return []
        child = db.get(Child, assigned)
        return [child] if child is not None else []
    return db.execute(
        select(Child).where(Child.parent_id == parent.id).order_by(Child.created_at.desc())
    ).scalars().all()


def get_devices_for_actor(db: Session, parent: Parent) -> list[Device]:
    """Return devices visible to the authenticated actor through their children."""
    if _role(parent) == "child-view":
        assigned = parent.child_view_child_id
        if not assigned:
            return []
        return db.execute(
            select(Device)
            .where(Device.child_id == assigned)
            .order_by(Device.created_at.desc())
        ).scalars().all()
    return get_devices_for_parent(db, parent.id)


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