"""Supabase Auth for the API (DESIGN §7, §12; fault F12).

Every route except /health needs `Authorization: Bearer <Supabase access token>`.

- Tokens signed with the project's asymmetric keys (RS256/ES256, Supabase's new signing keys) are
  checked against the JWKS at `{SUPABASE_URL}/auth/v1/.well-known/jwks.json`.
- Tokens signed with the legacy shared secret (HS256) are accepted only if SUPABASE_JWT_SECRET is set.
- Audience must be `authenticated`; expiry is enforced.

Roles: the owner is OWNER_EMAIL; readers are rows in `app_users` (role `reader` or `owner`).
Anyone else with a valid Supabase login gets 403. The GitHub Actions expiry job uses a separate
shared secret (INTERNAL_CRON_SECRET) in the `X-Internal-Secret` header.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

import jwt
from fastapi import Depends, Header, HTTPException

from app.config import get_settings
from app.db.models import AppUser
from app.db.session import session_scope

AUDIENCE = "authenticated"
ASYMMETRIC = ("RS256", "ES256", "EdDSA")


@dataclass(frozen=True)
class User:
    email: str
    role: Literal["owner", "reader"]


@lru_cache(maxsize=4)
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)


def signing_key(token: str, supabase_url: str) -> Any:
    """The public key for an asymmetric token, from the project's JWKS (cached for an hour)."""
    url = f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
    return _jwks_client(url).get_signing_key_from_jwt(token).key


def decode_token(token: str) -> dict[str, Any]:
    """Verify a Supabase access token and return its claims. Raises HTTPException(401)."""
    s = get_settings()
    try:
        alg = jwt.get_unverified_header(token).get("alg", "")
    except jwt.PyJWTError:
        raise HTTPException(401, "malformed token") from None
    try:
        if alg == "HS256":
            if s.supabase_jwt_secret is None:
                raise HTTPException(401, "HS256 tokens are not accepted (no SUPABASE_JWT_SECRET)")
            return jwt.decode(token, s.supabase_jwt_secret.get_secret_value(), algorithms=["HS256"],
                              audience=AUDIENCE)
        if alg in ASYMMETRIC:
            if not s.supabase_url:
                raise HTTPException(401, "token verification is not configured (no SUPABASE_URL)")
            return jwt.decode(token, signing_key(token, s.supabase_url), algorithms=[alg],
                              audience=AUDIENCE)
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "token expired") from None
    except jwt.PyJWTError as exc:
        raise HTTPException(401, f"invalid token ({type(exc).__name__})") from None
    raise HTTPException(401, f"unsupported token algorithm {alg!r}")


def role_for(email: str) -> Literal["owner", "reader"] | None:
    """owner if OWNER_EMAIL, else the app_users role, else None."""
    owner = (get_settings().owner_email or "").strip().lower()
    if owner and email == owner:
        return "owner"
    with session_scope() as s:
        row = s.get(AppUser, email)
        if row is not None and row.role in ("owner", "reader"):
            return row.role  # type: ignore[return-value]
    return None


def current_user(authorization: str | None = Header(default=None)) -> User:
    """FastAPI dependency: the signed-in user with a role, or 401/403."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "sign in required", headers={"WWW-Authenticate": "Bearer"})
    claims = decode_token(authorization.split(" ", 1)[1].strip())
    email = str(claims.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(401, "token has no email")
    role = role_for(email)
    if role is None:
        raise HTTPException(403, "this account has no access to MarketPulse")
    return User(email=email, role=role)


def require_reader(user: User = Depends(current_user)) -> User:
    return user


def require_owner(user: User = Depends(current_user)) -> User:
    if user.role != "owner":
        raise HTTPException(403, "owner only")
    return user


def require_internal(x_internal_secret: str | None = Header(default=None)) -> None:
    """Shared-secret check for the GitHub Actions expiry job (constant-time compare)."""
    expected = get_settings().internal_cron_secret
    if expected is None or not expected.get_secret_value():
        raise HTTPException(503, "INTERNAL_CRON_SECRET is not configured")
    if not x_internal_secret or not hmac.compare_digest(
            x_internal_secret.encode(), expected.get_secret_value().encode()):
        raise HTTPException(401, "bad internal secret")
