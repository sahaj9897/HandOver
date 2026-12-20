
import base64
import re
import shlex
from urllib.parse import urlparse


class RepositoryCloner:
    """Clone public or private GitHub repositories into a Docker workspace."""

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

        return f"https://github.com/{owner}/{repository}.git"

    def clone(
        self,
        manager,
        sandbox_id: str,
        repository_url: str,
        branch: str | None = None,
        access_token: str | None = None,
    ) -> dict:

        validated_url = self.validate_github_url(repository_url)

        if branch and not re.fullmatch(r"[A-Za-z0-9_./-]+", branch):
            raise ValueError("Invalid branch name.")

        command_parts = [
            "git",
            "clone",
            "--depth",
            "1",
        ]

        if branch:
            command_parts.extend(["--branch", branch])

        command_parts.extend(["--", validated_url, "."])

        command = " ".join(
            shlex.quote(part)
            for part in command_parts
        )

        # Outside /workspace: git clone needs an empty folder.
        askpass_path = "/tmp/handover-git-askpass.sh"

        if access_token:
            # Keep the token out of the Git command and repository URL.
            askpass_script = (
                "#!/bin/sh\n"
                'case "$1" in\n'
                '  *Username*) printf "%s\\n" "x-access-token" ;;\n'
                '  *Password*) printf "%s\\n" '
                + shlex.quote(access_token)
                + " ;;\n"
                '  *) exit 1 ;;\n'
                "esac\n"
            )

            encoded = base64.b64encode(askpass_script.encode()).decode()

            manager.execute_command(
                sandbox_id,
                f"umask 077; echo {encoded} | base64 -d > {askpass_path}; "
                f"chmod 700 {askpass_path}",
            )

            command = (
                f"GIT_ASKPASS={askpass_path} "
                "GIT_TERMINAL_PROMPT=0 "
                + command
            )

        try:
            result = manager.execute_command(sandbox_id, command)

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

        finally:
            if access_token:
                manager.execute_command(
                    sandbox_id,
                    f"rm -f {shlex.quote(askpass_path)}",
                )
