import secrets
from urllib.parse import urlencode
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from app.core.config import settings
import httpx

GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"

STATE_COOKIE_NAME = "handover_github_oauth_state"


def get_state_serializer():
    if not settings.GITHUB_OAUTH_STATE_SECRET:
        raise RuntimeError("OAuth state secret is not configured.")

    return URLSafeTimedSerializer(
        settings.GITHUB_OAUTH_STATE_SECRET,
        salt="github-oauth-state",
    )


def generate_oauth_state() -> str:
    """Generate a cryptographically secure state value."""
    return secrets.token_urlsafe(32)


def sign_oauth_state(state: str) -> str:
    """Sign the state value before storing it in a cookie."""
    return get_state_serializer().dumps(state)


def verify_oauth_state(
    signed_state: str,
    received_state: str,
) -> bool:
    """Verify the callback state against the signed cookie."""

    try:
        original_state = get_state_serializer().loads(
            signed_state,
            max_age=settings.GITHUB_OAUTH_STATE_MAX_AGE,
        )
    except (BadSignature, SignatureExpired):
        return False

    return secrets.compare_digest(original_state, received_state)



def build_github_authorization_url(state: str) -> str:
    """Build the GitHub authorization URL."""

    if not settings.GITHUB_CLIENT_ID:
        raise RuntimeError("GitHub Client ID is not configured.")

    params = {
        "client_id": settings.GITHUB_CLIENT_ID,
        "redirect_uri": settings.GITHUB_CALLBACK_URL,
        "state": state,
    }

    return f"{GITHUB_AUTHORIZE_URL}?{urlencode(params)}"



def exchange_oauth_code(code: str) -> dict:
    if not settings.GITHUB_CLIENT_ID:
        raise RuntimeError("GitHub Client ID is not configured.")

    if not settings.GITHUB_CLIENT_SECRET:
        raise RuntimeError("GitHub Client Secret is not configured.")

    response = httpx.post(
        "https://github.com/login/oauth/access_token",
        data={
            "client_id": settings.GITHUB_CLIENT_ID,
            "client_secret": settings.GITHUB_CLIENT_SECRET,
            "code": code,
            "redirect_uri": settings.GITHUB_CALLBACK_URL,
        },
        headers={"Accept": "application/json"},
        timeout=15.0,
    )

    response.raise_for_status()
    token_data = response.json()

    if token_data.get("error") or not token_data.get("access_token"):
        raise RuntimeError("GitHub authorization code exchange failed.")

    return token_data

def refresh_github_access_token(refresh_token: str) -> dict:
    """Exchange an expired GitHub access token's refresh token for new tokens."""

    if not settings.GITHUB_CLIENT_ID:
        raise RuntimeError("GitHub Client ID is not configured.")

    if not settings.GITHUB_CLIENT_SECRET:
        raise RuntimeError("GitHub Client Secret is not configured.")

    if not refresh_token:
        raise RuntimeError("GitHub refresh token is missing.")

    try:
        response = httpx.post(
            "https://github.com/login/oauth/access_token",
            data={
                "client_id": settings.GITHUB_CLIENT_ID,
                "client_secret": settings.GITHUB_CLIENT_SECRET,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
            headers={"Accept": "application/json"},
            timeout=15.0,
        )
        response.raise_for_status()

    except httpx.RequestError as exc:
        raise RuntimeError(
            "Could not connect to GitHub to refresh the token."
        ) from exc

    except httpx.HTTPStatusError as exc:
        raise RuntimeError(
            "GitHub rejected the token refresh request."
        ) from exc

    token_data = response.json()

    if token_data.get("error") or not token_data.get("access_token"):
        raise RuntimeError(
            "GitHub could not refresh the access token."
        )

    if not token_data.get("refresh_token"):
        raise RuntimeError(
            "GitHub did not return a replacement refresh token."
        )

    return token_data
