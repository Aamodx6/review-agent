"""Minimal RBAC dependency for FastAPI routes (Phase 11)."""

from enum import StrEnum

from fastapi import Header, HTTPException


class Role(StrEnum):
    VIEWER = "viewer"
    REVIEWER = "reviewer"
    ADMIN = "admin"


_ROLE_RANK = {Role.VIEWER: 1, Role.REVIEWER: 2, Role.ADMIN: 3}


def require_role(minimum: Role, x_role: str | None = Header(default=None)) -> Role:
    """Verify caller role meets minimum privilege when RBAC header is supplied."""
    role_str = (x_role or Role.REVIEWER.value).lower()
    try:
        caller = Role(role_str)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=f"Invalid role: {role_str}") from exc
    if _ROLE_RANK[caller] < _ROLE_RANK[minimum]:
        raise HTTPException(status_code=403, detail=f"Requires {minimum.value} role")
    return caller
