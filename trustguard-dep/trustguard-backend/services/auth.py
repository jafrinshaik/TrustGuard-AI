"""Administrator authentication (static bearer key from ADMIN_API_KEY, constant-time compare)."""
from __future__ import annotations

import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config import get_settings

bearer_scheme = HTTPBearer(auto_error=False, description="Administrator API key (ADMIN_API_KEY)")


def require_admin(creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> str:
    expected = get_settings().admin_api_key
    if not expected:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Admin endpoints are disabled: ADMIN_API_KEY is not configured on the server.")
    if creds is None or creds.scheme.lower() != "bearer" or not secrets.compare_digest(
            creds.credentials.encode(), expected.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing administrator credentials.",
                            headers={"WWW-Authenticate": "Bearer"})
    return "admin"
