"""Approval identity for local demo mode and a server configured with Streamlit OIDC."""
import math
import os
import time
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Union


@dataclass(frozen=True)
class Actor:
    subject: str
    name: str
    permissions: frozenset
    authenticated: bool = False
    expires_at: Optional[float] = None


def auth_required() -> bool:
    value = os.environ.get("VP_AUTH_REQUIRED", "false").strip().lower()
    if value not in ("true", "1", "yes", "false", "0", "no"):
        raise ValueError("VP_AUTH_REQUIRED must be true or false; refusing an ambiguous approval mode.")
    return value in ("true", "1", "yes")


def actor_from_claims(claims: Mapping[str, Any]) -> Actor:
    """Only pass claims from st.user, whose ID token Streamlit has verified server-side.

    The allowlists are server settings, never values supplied by the browser or model.
    A provider must supply sub, iss, email and email_verified to enable approvals.
    """
    if not claims.get("is_logged_in") or claims.get("email_verified") is not True:
        raise PermissionError("Sign in with a verified email address to approve proposals.")
    expires = claims.get("exp")
    if (isinstance(expires, bool) or not isinstance(expires, (int, float))
            or not math.isfinite(expires) or not expires > time.time()):
        raise PermissionError("This identity has expired. Sign out and sign in again.")
    email = str(claims.get("email", "")).strip().lower()
    subject, issuer = claims.get("sub"), claims.get("iss")
    if not email or not subject or not issuer:
        raise PermissionError("The identity provider did not supply the required identity claims.")
    permissions = set()
    for setting, permission in (("VP_REVIEWERS", "answer"), ("VP_APPROVERS", "release")):
        allowed = {x.strip().lower() for x in os.environ.get(setting, "").split(",") if x.strip()}
        if email in allowed:
            permissions.add(permission)
    return Actor(f"{issuer}|{subject}", email, frozenset(permissions), True, expires)


def require_actor(person: Union[str, Actor], permission: str) -> Actor:
    if isinstance(person, Actor):
        if not person.authenticated or not person.subject.strip() or not person.name.strip():
            raise PermissionError("An authenticated identity is required.")
        if person.expires_at is None or person.expires_at <= time.time():
            raise PermissionError("This identity has expired. Sign out and sign in again.")
        if permission not in person.permissions:
            raise PermissionError(f"This account is not permitted to {permission} proposals.")
        return person
    if auth_required():
        raise PermissionError("A typed name is not an authenticated approval. Sign in first.")
    if not isinstance(person, str) or not person.strip():
        raise ValueError("Give the name of the person who decides.")
    return Actor(f"demo:{person.strip()}", person.strip(), frozenset({"answer", "release"}))
