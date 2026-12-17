
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def get_fernet() -> Fernet:
    """Create the encryption handler using the configured key."""

    if not settings.GITHUB_TOKEN_ENCRYPTION_KEY:
        raise RuntimeError(
            "GitHub token encryption key is not configured."
        )

    try:
        return Fernet(
            settings.GITHUB_TOKEN_ENCRYPTION_KEY.encode("utf-8")
        )
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            "GitHub token encryption key is invalid."
        ) from exc


def encrypt_github_token(token: str) -> str:
    """Encrypt a GitHub access token before database storage."""

    encrypted = get_fernet().encrypt(token.encode("utf-8"))
    return encrypted.decode("utf-8")


def decrypt_github_token(encrypted_token: str) -> str:
    """Decrypt a GitHub token when the backend needs it."""

    try:
        decrypted = get_fernet().decrypt(
            encrypted_token.encode("utf-8")
        )
        return decrypted.decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError(
            "Could not decrypt GitHub access token."
        ) from exc
