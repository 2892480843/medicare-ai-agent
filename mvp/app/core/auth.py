"""Users, roles, RBAC dependencies (P6).

Roles map to the medical-insurance personas in 架构设计 §1 (稽核员 / 飞检专家 /
监管分析师 / 管理员). When AUTH_ENABLED is false (demo/test default) every
dependency resolves to an anonymous admin, so nothing is gated — the MVP runs
exactly as before. Turn AUTH_ENABLED on and the same routes require a JWT.
"""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings
from app.core.security import decode_token, hash_password, verify_password


@dataclass
class User:
    username: str
    role: str


# role → permission set (稽核员/飞检专家/监管分析师/管理员)
ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": {"audit", "feedback", "batch", "read", "admin"},
    "auditor": {"audit", "feedback", "read"},      # 稽核员
    "inspector": {"batch", "audit", "read"},       # 飞检专家
    "analyst": {"read"},                            # 监管分析师
}

# used when AUTH_ENABLED is false → full access, no gating
ANONYMOUS = User(username="anonymous", role="admin")

# seeded demo users: username -> (hashed_password, role)
_USERS: dict[str, tuple[str, str]] = {}
_DEFAULTS = [
    ("admin", "admin123", "admin"),
    ("auditor", "audit123", "auditor"),
    ("inspector", "inspect123", "inspector"),
    ("analyst", "analyst123", "analyst"),
]


def _ensure_seeded() -> None:
    if not _USERS:
        for username, pw, role in _DEFAULTS:
            _USERS[username] = (hash_password(pw), role)


def authenticate(username: str, password: str) -> User | None:
    _ensure_seeded()
    rec = _USERS.get(username)
    if not rec:
        return None
    hashed, role = rec
    if not verify_password(password, hashed):
        return None
    return User(username=username, role=role)


_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> User:
    if not settings.auth_enabled:
        return ANONYMOUS
    if creds is None:
        raise HTTPException(401, "需要登录（缺少 Bearer token）")
    payload = decode_token(creds.credentials)
    if not payload:
        raise HTTPException(401, "token 无效或已过期")
    return User(username=payload.get("sub", ""), role=payload.get("role", ""))


def require_role(*roles: str):
    """Dependency factory: 403 unless the user holds one of `roles`."""

    def _dep(user: User = Depends(get_current_user)) -> User:
        if not settings.auth_enabled:
            return user
        if user.role not in roles:
            raise HTTPException(
                403, f"权限不足：需要角色 {list(roles)}，当前为 {user.role}"
            )
        return user

    return _dep


def has_permission(user: User, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(user.role, set())
