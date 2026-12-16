
import re
import shlex
from urllib.parse import urlparse


class RepositoryCloner:
    """Clone public GitHub repositories into a Docker workspace."""

    @staticmethod
    def validate_github_url(repository_url: str) -> str:

        if not isinstance(repository_url, str):
            raise ValueError("Repository URL must be a string.")

        parsed = urlparse(repository_url.strip())

        if (
            parsed.scheme != "https"
            or parsed.hostname != "github.com"
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "Only HTTPS GitHub repository URLs are supported."
            )

        path = parsed.path.strip("/")

        if path.endswith(".git"):
            path = path[:-4]

        if not re.fullmatch(
            r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",
            path,
        ):
            raise ValueError("Invalid GitHub repository URL.")

        owner, repository = path.split("/")

        if owner in {".", ".."} or repository in {".", ".."}:
            raise ValueError("Invalid repository path.")

        return (
            f"https://github.com/{owner}/{repository}.git"
        )

    def clone(
        self,
        manager,
        sandbox_id: str,
        repository_url: str,
        branch: str | None = None,
    ) -> dict:

        validated_url = self.validate_github_url(
            repository_url
        )

        command_parts = [
            "git",
            "clone",
            "--depth",
            "1",
        ]

        if branch:

            if not re.fullmatch(
                r"[A-Za-z0-9_./-]+",
                branch,
            ):
                raise ValueError("Invalid branch name.")

            command_parts.extend([
                "--branch",
                branch,
            ])

        command_parts.extend([
            "--",
            validated_url,
            ".",
        ])

        command = " ".join(
            shlex.quote(part)
            for part in command_parts
        )

        result = manager.execute_command(
            sandbox_id,
            command,
        )

        if result.get("exit_code") != 0:
            raise RuntimeError(
                "GitHub repository cloning failed:\n"
                + result.get("output", "")
            )

        return {
            "status": "cloned",
            "repository_url": validated_url,
            "branch": branch,
            "output": result.get("output", ""),
        }
