
import hashlib
import secrets
from datetime import datetime, timedelta, timezone


GITHUB_SESSION_DURATION = timedelta(days=7)


def generate_session_token() -> str:
    """Generate a secure random browser session token."""
    return secrets.token_urlsafe(32)


def hash_session_token(session_token: str) -> str:
    """Hash the session token before database storage."""
    return hashlib.sha256(
        session_token.encode("utf-8")
    ).hexdigest()


def get_session_expiration() -> datetime:
    """Calculate the browser session expiration time."""
    return datetime.now(timezone.utc) + GITHUB_SESSION_DURATION
