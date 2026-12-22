import os
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


bearer_scheme = HTTPBearer(scheme_name="UserBearer", auto_error=False)


def get_current_user_id(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> UUID:
    invalid_token = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="A valid user access token is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or not credentials.credentials:
        raise invalid_token

    unavailable = HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Authentication service unavailable.",
    )
    try:
        response = httpx.get(
            f"{os.environ['SUPABASE_URL'].rstrip('/')}/auth/v1/user",
            headers={
                "apikey": os.environ["SUPABASE_PUBLISHABLE_KEY"],
                "Authorization": f"Bearer {credentials.credentials}",
            },
            timeout=5.0,
        )
    except (httpx.RequestError, KeyError):
        raise unavailable from None

    if response.status_code in (400, 401, 403):
        raise invalid_token
    if response.status_code != 200:
        raise unavailable

    try:
        return UUID(response.json()["id"])
    except (ValueError, KeyError, TypeError):
        raise invalid_token from None
