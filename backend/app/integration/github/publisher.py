"""Create a branch, a commit and a pull request through GitHub's API."""

import httpx

from app.core.config import settings
from app.integration.github.client import GitHubAPIError


class GitHubPublisher:

    def __init__(self, token: str, owner: str, repo: str, transport=None):
        self.owner = owner
        self.http = httpx.Client(
            base_url=f"{settings.GITHUB_API_URL}/repos/{owner}/{repo}",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=30.0,
            transport=transport,
        )

    def call(self, method, path, ok=(200, 201), **kwargs):
        try:
            response = self.http.request(method, path, **kwargs)
        except httpx.RequestError as exc:
            raise GitHubAPIError("Could not connect to GitHub.") from exc

        if response.status_code in ok:
            return response.json()

        try:
            message = response.json().get("message", "")
        except ValueError:
            message = ""

        if response.status_code in (403, 404):
            raise GitHubAPIError(
                f"GitHub refused access ({message}). The HandOver GitHub App "
                "needs the repository permissions Contents: Read and write "
                "and Pull requests: Read and write. After changing them, "
                "accept the new permissions in the app's installation."
            )

        raise GitHubAPIError(
            f"GitHub answered {response.status_code}: {message}"
        )

    def publish(self, base_commit, target, branch, files, title, body) -> dict:
        """
        Safe to repeat: a second call updates the same HandOver branch and
        returns the pull request that is already open.
        """
        if not branch.startswith("handover/"):
            raise ValueError("HandOver only writes to its own branches.")

        base = self.call("GET", f"/git/commits/{base_commit}")
        entries = []

        for file in files:
            sha = None
            if file["content"] is not None:
                sha = self.call("POST", "/git/blobs", json={
                    "content": file["content"], "encoding": "base64",
                })["sha"]
            entries.append({
                "path": file["path"], "mode": file["mode"] or "100644",
                "type": "blob", "sha": sha,
            })

        tree = self.call("POST", "/git/trees", json={
            "base_tree": base["tree"]["sha"], "tree": entries,
        })
        commit = self.call("POST", "/git/commits", json={
            "message": title, "tree": tree["sha"], "parents": [base_commit],
        })

        created = self.call(
            "POST", "/git/refs", ok=(201, 422),
            json={"ref": f"refs/heads/{branch}", "sha": commit["sha"]},
        )
        if "ref" not in created:
            self.call(
                "PATCH", f"/git/refs/heads/{branch}",
                json={"sha": commit["sha"], "force": True},
            )

        pull = self.call("POST", "/pulls", ok=(201, 422), json={
            "title": title, "head": branch, "base": target, "body": body,
        })
        if "html_url" not in pull:
            existing = self.call("GET", "/pulls", params={
                "head": f"{self.owner}:{branch}", "state": "open",
            })
            if not existing:
                raise GitHubAPIError(
                    "The branch was pushed, but GitHub did not create the "
                    f"pull request: {pull.get('message')} "
                    f"{pull.get('errors') or ''}"
                )
            pull = existing[0]

        return {
            "branch": branch, "commit": commit["sha"],
            "pull_request_url": pull["html_url"],
            "pull_request_number": pull["number"],
        }
