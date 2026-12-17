
import time
from pathlib import Path

import jwt

from app.core.config import settings


def get_private_key() -> str:
    """
    Load the GitHub App private key from the configured PEM file.
    """

    if not settings.GITHUB_PRIVATE_KEY_PATH:
        raise RuntimeError("GitHub private key path is not configured.")

    key_path = Path(settings.GITHUB_PRIVATE_KEY_PATH)

    # Resolve relative paths from the backend directory.
    if not key_path.is_absolute():
        backend_dir = Path(__file__).resolve().parents[3]
        key_path = backend_dir / key_path

    if not key_path.is_file():
        raise FileNotFoundError(
            f"GitHub private key not found at: {key_path}"
        )

    return key_path.read_text(encoding="utf-8")


def create_github_app_jwt() -> str:
    """
    Generate a short-lived JWT that identifies HandOver
    as a GitHub App.
    """

    if not settings.GITHUB_APP_ID:
        raise RuntimeError("GitHub App ID is not configured.")

    private_key = get_private_key()

    now = int(time.time())

    payload = {
        "iat": now - 60,
        "exp": now + (9 * 60),
        "iss": settings.GITHUB_APP_ID,
    }

    token = jwt.encode(
        payload,
        private_key,
        algorithm="RS256",
    )

    return token
