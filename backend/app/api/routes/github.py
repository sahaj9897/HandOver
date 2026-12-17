import logging

from fastapi import APIRouter, Request, HTTPException, Depends, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db

from app.integration.github.oauth import (
    generate_oauth_state,
    sign_oauth_state,
    verify_oauth_state,
    build_github_authorization_url,
    exchange_oauth_code,
    STATE_COOKIE_NAME,
)


from app.integration.github.connections import (
    save_github_connection,
    get_github_connection_by_session,
    get_valid_github_access_token,
)



from app.integration.github.client import (
    get_user_installations,
    get_user_installation_repositories,
    get_authenticated_github_user,
    get_repository_branches,
    GitHubAPIError,
)



router = APIRouter(prefix="/github", tags=["GitHub"])


@router.get("/connect")
def connect_github():
    """Start GitHub OAuth authorization."""

    state = generate_oauth_state()
    signed_state = sign_oauth_state(state)

    authorization_url = build_github_authorization_url(state)

    response = RedirectResponse(
        url=authorization_url,
        status_code=302,
    )

    response.set_cookie(
        key=STATE_COOKIE_NAME,
        value=signed_state,
        max_age=settings.GITHUB_OAUTH_STATE_MAX_AGE,
        httponly=True,
        secure=False,  # Local development only
        samesite="lax",
        path="/api/github/callback",
    )

    return response


@router.get("/callback")
def github_callback(
    request: Request,
    db: Session = Depends(get_db),
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    """Complete GitHub OAuth and save the GitHub connection."""

    if error:
        raise HTTPException(
            status_code=400,
            detail="GitHub authorization was denied.",
        )

    if not code or not state:
        raise HTTPException(
            status_code=400,
            detail="Missing GitHub authorization code or state.",
        )

    signed_state = request.cookies.get(STATE_COOKIE_NAME)

    if not signed_state or not verify_oauth_state(signed_state, state):
        raise HTTPException(
            status_code=400,
            detail="Invalid or expired OAuth state.",
        )

    try:
        # Exchange OAuth authorization code for tokens.
        token_data = exchange_oauth_code(code)

        # Retrieve the GitHub account that authorized HandOver.
        github_user = get_authenticated_github_user(
            token_data["access_token"]
        )

        # Encrypt and save tokens, and create a browser session.
        connection, session_token = save_github_connection(
            db=db,
            github_user=github_user,
            token_data=token_data,
        )

    except GitHubAPIError:
        raise HTTPException(
            status_code=502,
            detail="Could not retrieve GitHub account information.",
        )
    except Exception:
        logging.exception("GitHub connection callback failed")
        raise HTTPException(
            status_code=500,
            detail="Could not save the GitHub connection.",
        )

    # Return to the React frontend.
    response = RedirectResponse(
        url="http://localhost:5173/?github=connected",
        status_code=303,
    )

    # Give the browser its opaque session token.
    # The GitHub OAuth tokens never go to React.
    response.set_cookie(
        key=settings.GITHUB_SESSION_COOKIE_NAME,
        value=session_token,
        max_age=settings.GITHUB_SESSION_MAX_AGE,
        httponly=True,
        secure=False,  # Local development only
        samesite="lax",
        path="/api",
    )

    # Remove the one-time OAuth state cookie.
    response.delete_cookie(
        key=STATE_COOKIE_NAME,
        path="/api/github/callback",
    )

    return response



@router.get("/status")
def github_connection_status(
    request: Request,
    db: Session = Depends(get_db),
):
    """Check whether this browser has an active GitHub connection."""

    session_token = request.cookies.get(
        settings.GITHUB_SESSION_COOKIE_NAME
    )

    if not session_token:
        return {
            "connected": False,
            "github_username": None,
        }

    connection = get_github_connection_by_session(
        db=db,
        session_token=session_token,
    )

    if not connection:
        return {
            "connected": False,
            "github_username": None,
        }

    return {
        "connected": True,
        "github_username": connection.github_username,
    }





@router.get("/repositories")
def get_github_repositories(
    request: Request,
    db: Session = Depends(get_db),
):
    """Retrieve repositories accessible to the connected GitHub user."""

    session_token = request.cookies.get(
        settings.GITHUB_SESSION_COOKIE_NAME
    )

    if not session_token:
        raise HTTPException(
            status_code=401,
            detail="GitHub is not connected.",
        )

    connection = get_github_connection_by_session(
        db=db,
        session_token=session_token,
    )

    if not connection:
        raise HTTPException(
            status_code=401,
            detail="GitHub session is invalid or expired.",
        )

    try:
        user_access_token = get_valid_github_access_token(
            db=db,
            connection=connection,
        )

        installations = get_user_installations(
            user_access_token
        )

        all_repositories = {}

        for installation in installations:
            repositories = get_user_installation_repositories(
                user_access_token=user_access_token,
                installation_id=installation["id"],
            )

            for repo in repositories:
                all_repositories[repo["id"]] = {
                    "id": repo["id"],
                    "name": repo["name"],
                    "full_name": repo["full_name"],
                    "private": repo["private"],
                    "description": repo.get("description"),
                    "html_url": repo["html_url"],
                    "default_branch": repo.get("default_branch"),
                    "owner": repo["owner"]["login"],
                }

        return {
            "repositories": list(all_repositories.values()),
        }

    except GitHubAPIError:
        raise HTTPException(
            status_code=502,
            detail="Could not retrieve repositories from GitHub.",
        )

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while retrieving repositories.",
        )



@router.delete("/disconnect")
def disconnect_github(
    request: Request,
    db: Session = Depends(get_db),
):
    """Disconnect GitHub from this browser session."""

    session_token = request.cookies.get(
        settings.GITHUB_SESSION_COOKIE_NAME
    )

    if session_token:
        connection = get_github_connection_by_session(
            db=db,
            session_token=session_token,
        )

        if connection:
            try:
                db.delete(connection)
                db.commit()
            except Exception:
                db.rollback()
                raise HTTPException(
                    status_code=500,
                    detail="Could not disconnect GitHub.",
                )

    response = Response(
        content='{"message":"GitHub disconnected successfully."}',
        media_type="application/json",
    )

    response.delete_cookie(
        key=settings.GITHUB_SESSION_COOKIE_NAME,
        path="/api",
    )

    return response




@router.get("/repositories/{owner}/{repo}/branches")
def get_github_repository_branches(
    owner: str,
    repo: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Retrieve branches for a selected GitHub repository."""

    session_token = request.cookies.get(
        settings.GITHUB_SESSION_COOKIE_NAME
    )

    if not session_token:
        raise HTTPException(
            status_code=401,
            detail="GitHub is not connected.",
        )

    connection = get_github_connection_by_session(
        db=db,
        session_token=session_token,
    )

    if not connection:
        raise HTTPException(
            status_code=401,
            detail="GitHub session is invalid or expired.",
        )

    try:
        user_access_token = get_valid_github_access_token(
            db=db,
            connection=connection,
        )

        branches = get_repository_branches(
            user_access_token=user_access_token,
            owner=owner,
            repo=repo,
        )

        return {
            "repository": f"{owner}/{repo}",
            "branches": [
                {
                    "name": branch["name"],
                    "commit_sha": branch["commit"]["sha"],
                    "protected": branch["protected"],
                }
                for branch in branches
            ],
        }

    except GitHubAPIError:
        raise HTTPException(
            status_code=502,
            detail="Could not retrieve branches from GitHub.",
        )

    except Exception:
        logging.exception("Could not retrieve GitHub repository branches")
        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while retrieving branches.",
        )
