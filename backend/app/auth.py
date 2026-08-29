"""Supabase Auth JWT verification.

Provides a single FastAPI dependency, ``get_current_user``, that validates the
``Authorization: Bearer <token>`` header against Supabase's public JWKS and
returns the authenticated user's id and access token. Route handlers depend on
it and stay free of auth logic.
"""

import os

import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from app.utils.logger import get_logger

load_dotenv()

logger = get_logger(__name__)

SUPABASE_URL = os.environ["SUPABASE_URL"]
JWKS_URL = f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json"
JWT_AUDIENCE = "authenticated"  # aud claim Supabase sets on user tokens

_jwks_client = PyJWKClient(JWKS_URL)
_bearer = HTTPBearer(auto_error=False)


class CurrentUser:
    """Authenticated user derived from a verified Supabase JWT."""

    def __init__(self, user_id: str, token: str):
        self.id = user_id
        self.token = token


def verify_token(token: str) -> str:
    """Verify a Supabase access token and return its ``sub`` (user id)."""
    try:
        signing_key = _jwks_client.get_signing_key_from_jwt(token)
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["ES256"],
            audience=JWT_AUDIENCE,
            issuer=f"{SUPABASE_URL}/auth/v1",
            options={"require": ["exp", "sub"]},
        )
    except jwt.ExpiredSignatureError as e:
        logger.error(f"Expired token: {e}")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token expired")
    except jwt.PyJWTError as e:
        logger.error(f"Invalid token error: {e}")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")
    return payload["sub"]


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
) -> CurrentUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Missing or invalid Authorization header"
        )
    user_id = verify_token(credentials.credentials)
    return CurrentUser(user_id=user_id, token=credentials.credentials)


def get_db(user: CurrentUser = Depends(get_current_user)):
    """Supabase client scoped to the authenticated user (RLS applies)."""
    from app.supabase_client import get_user_client

    return get_user_client(user.token)
