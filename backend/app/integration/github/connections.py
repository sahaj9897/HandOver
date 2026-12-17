
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.github_connections import GitHubConnection
from app.integration.github.session import (
    generate_session_token,
    hash_session_token,
    get_session_expiration,
)
from app.integration.github.token_crypto import (
    encrypt_github_token,
)

from datetime import datetime, timedelta, timezone

from app.integration.github.token_crypto import (
    encrypt_github_token,
    decrypt_github_token,
)

from app.integration.github.oauth import (
    refresh_github_access_token,
)

def save_github_connection(
    db: Session,
    github_user: dict,
    token_data: dict,
) -> tuple[GitHubConnection, str]:
    """
    Save an encrypted GitHub connection and create a browser session.

    Returns:
        The saved connection and the raw browser session token.
    """

    now = datetime.now(timezone.utc)

    access_token = token_data.get("access_token")
    refresh_token = token_data.get("refresh_token")

    if not access_token:
        raise ValueError("GitHub access token is missing.")

    session_token = generate_session_token()

    access_expires_in = token_data.get("expires_in")
    refresh_expires_in = token_data.get("refresh_token_expires_in")

    connection = GitHubConnection(
        user_id=None,
        github_user_id=str(github_user["id"]),
        github_username=github_user["login"],
        encrypted_access_token=encrypt_github_token(access_token),
        encrypted_refresh_token=(
            encrypt_github_token(refresh_token)
            if refresh_token else None
        ),
        access_token_expires_at=(
            now + timedelta(seconds=access_expires_in)
            if access_expires_in else None
        ),
        refresh_token_expires_at=(
            now + timedelta(seconds=refresh_expires_in)
            if refresh_expires_in else None
        ),
        session_token_hash=hash_session_token(session_token),
        session_expires_at=get_session_expiration(),
    )

    try:
        db.add(connection)
        db.commit()
        db.refresh(connection)
    except Exception:
        db.rollback()
        raise

    return connection, session_token


def get_github_connection_by_session(
    db: Session,
    session_token: str,
) -> GitHubConnection | None:
    """Find an active GitHub connection using a browser session token."""

    session_hash = hash_session_token(session_token)

    connection = (
        db.query(GitHubConnection)
        .filter(
            GitHubConnection.session_token_hash == session_hash,
            GitHubConnection.session_expires_at > datetime.now(timezone.utc),
        )
        .first()
    )

    return connection



def get_valid_github_access_token(
    db: Session,
    connection: GitHubConnection,
) -> str:
    """
    Return a valid GitHub access token.

    Refresh the token when it is expired or will expire
    within the next five minutes.
    """

    now = datetime.now(timezone.utc)
    refresh_buffer = timedelta(minutes=5)

    # No expiry information means we cannot determine whether
    # the access token needs refreshing.
    if (
        connection.access_token_expires_at is None
        or connection.access_token_expires_at > now + refresh_buffer
    ):
        return decrypt_github_token(
            connection.encrypted_access_token
        )

    if not connection.encrypted_refresh_token:
        raise RuntimeError(
            "GitHub refresh token is unavailable. Reconnect GitHub."
        )

    if (
        connection.refresh_token_expires_at is not None
        and connection.refresh_token_expires_at <= now
    ):
        raise RuntimeError(
            "GitHub refresh token has expired. Reconnect GitHub."
        )

    old_refresh_token = decrypt_github_token(
        connection.encrypted_refresh_token
    )

    # Ask GitHub for replacement credentials.
    token_data = refresh_github_access_token(
        old_refresh_token
    )

    access_token = token_data["access_token"]
    refresh_token = token_data["refresh_token"]

    access_expires_in = token_data.get("expires_in")
    refresh_expires_in = token_data.get("refresh_token_expires_in")

    # Encrypt and replace both tokens.
    connection.encrypted_access_token = encrypt_github_token(
        access_token
    )

    connection.encrypted_refresh_token = encrypt_github_token(
        refresh_token
    )

    connection.access_token_expires_at = (
        now + timedelta(seconds=access_expires_in)
        if access_expires_in else None
    )

    connection.refresh_token_expires_at = (
        now + timedelta(seconds=refresh_expires_in)
        if refresh_expires_in else None
    )

    try:
        db.commit()
        db.refresh(connection)
    except Exception:
        db.rollback()
        raise

    return access_token
