"""JWT creation and decoding using PyJWT."""
from datetime import datetime, timedelta, timezone

import jwt

from app.config import settings


def create_jwt(user_id: int, session_version: int = 1) -> str:
    """Issue a session JWT. `ver` carries the user's current session_version so
    the cookie loader can reject tokens from revoked sessions."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(days=settings.JWT_EXPIRE_DAYS),
        "ver": session_version,
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_jwt(token: str) -> dict:
    """Raises jwt.PyJWTError on invalid/expired token."""
    return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
