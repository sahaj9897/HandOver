import httpx

from app.integration.github.auth import create_github_app_jwt


GITHUB_API_BASE_URL = "https://api.github.com"


class GitHubAPIError(Exception):
    """Raised when GitHub returns an unsuccessful API response."""


def get_github_headers() -> dict[str, str]:
    """Create headers for GitHub App authentication."""

    token = create_github_app_jwt()

    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def get_app_installations() -> list[dict]:
    """
    Retrieve installations of this GitHub App.

    This request authenticates HandOver as an app,
    not as an individual GitHub user.
    """

    url = f"{GITHUB_API_BASE_URL}/app/installations"

    try:
        response = httpx.get(
            url,
            headers=get_github_headers(),
            timeout=15.0,
        )
    except httpx.RequestError as exc:
        raise GitHubAPIError(
            "Could not connect to GitHub."
        ) from exc

    if response.status_code != 200:
        raise GitHubAPIError(
            f"GitHub API returned HTTP {response.status_code}."
        )

    return response.json()



def get_user_installations(user_access_token: str) -> list[dict]:
    """List GitHub App installations accessible to a user."""

    url = f"{GITHUB_API_BASE_URL}/user/installations"

    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {user_access_token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    try:
        response = httpx.get(
            url,
            headers=headers,
            timeout=15.0,
        )
    except httpx.RequestError as exc:
        raise GitHubAPIError(
            "Could not connect to GitHub."
        ) from exc

    if response.status_code != 200:
        raise GitHubAPIError(
            f"GitHub API returned HTTP {response.status_code}."
        )

    return response.json().get("installations", [])



def create_installation_access_token(installation_id: int) -> str:
    """Create an access token for a GitHub App installation."""

    url = (
        f"{GITHUB_API_BASE_URL}/app/installations/"
        f"{installation_id}/access_tokens"
    )

    try:
        response = httpx.post(
            url,
            headers=get_github_headers(),
            timeout=15.0,
        )
    except httpx.RequestError as exc:
        raise GitHubAPIError(
            "Could not connect to GitHub."
        ) from exc

    if response.status_code != 201:
        raise GitHubAPIError(
            f"GitHub API returned HTTP {response.status_code} "
            "while creating installation token."
        )

    token_data = response.json()
    access_token = token_data.get("token")

    if not access_token:
        raise GitHubAPIError(
            "GitHub did not return an installation access token."
        )

    return access_token



def get_installation_repositories(
    installation_token: str,
) -> list[dict]:
    """Fetch all repositories accessible to an installation."""

    url = f"{GITHUB_API_BASE_URL}/installation/repositories"

    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {installation_token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    repositories = []

    while url:
        try:
            response = httpx.get(
                url,
                headers=headers,
                params={"per_page": 100} if not repositories else None,
                timeout=15.0,
            )
        except httpx.RequestError as exc:
            raise GitHubAPIError(
                "Could not connect to GitHub."
            ) from exc

        if response.status_code != 200:
            raise GitHubAPIError(
                f"GitHub API returned HTTP {response.status_code} "
                "while fetching repositories."
            )

        data = response.json()
        repositories.extend(data.get("repositories", []))

        url = response.links.get("next", {}).get("url")

    return repositories



def get_authenticated_github_user(
    user_access_token: str,
) -> dict:
    """Retrieve the GitHub profile for the authorized user."""

    url = f"{GITHUB_API_BASE_URL}/user"

    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {user_access_token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    try:
        response = httpx.get(
            url,
            headers=headers,
            timeout=15.0,
        )
    except httpx.RequestError as exc:
        raise GitHubAPIError(
            "Could not connect to GitHub."
        ) from exc

    if response.status_code != 200:
        raise GitHubAPIError(
            f"GitHub API returned HTTP {response.status_code} "
            "while retrieving user profile."
        )

    user_data = response.json()

    if not user_data.get("id") or not user_data.get("login"):
        raise GitHubAPIError(
            "GitHub returned an incomplete user profile."
        )

    return user_data



def get_user_installation_repositories(
    user_access_token: str,
    installation_id: int,
) -> list[dict]:
    """Get repositories accessible to the user in an installation."""

    url = (
        f"{GITHUB_API_BASE_URL}/user/installations/"
        f"{installation_id}/repositories"
    )

    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {user_access_token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    repositories = []

    while url:
        try:
            response = httpx.get(
                url,
                headers=headers,
                params={"per_page": 100} if not repositories else None,
                timeout=15.0,
            )
        except httpx.RequestError as exc:
            raise GitHubAPIError(
                "Could not connect to GitHub."
            ) from exc

        if response.status_code != 200:
            raise GitHubAPIError(
                f"GitHub API returned HTTP {response.status_code} "
                "while fetching user repositories."
            )

        data = response.json()
        repositories.extend(data.get("repositories", []))

        url = response.links.get("next", {}).get("url")

    return repositories




def get_repository_branches(
    user_access_token: str,
    owner: str,
    repo: str,
) -> list[dict]:
    """Fetch all branches for a GitHub repository."""

    url = (
        f"{GITHUB_API_BASE_URL}/repos/"
        f"{owner}/{repo}/branches"
    )

    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {user_access_token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    branches = []

    while url:
        try:
            response = httpx.get(
                url,
                headers=headers,
                params={"per_page": 100} if not branches else None,
                timeout=15.0,
            )
        except httpx.RequestError as exc:
            raise GitHubAPIError(
                "Could not connect to GitHub."
            ) from exc

        if response.status_code != 200:
            raise GitHubAPIError(
                f"GitHub API returned HTTP {response.status_code} "
                "while fetching repository branches."
            )

        branches.extend(response.json())
        url = response.links.get("next", {}).get("url")

    return branches
