
from typing import Any


def get_install_command(project_info: dict[str, Any]) -> str | None:
    """
    Generate an installation command for a single application.
    """

    project_type = project_info.get("type")
    directory = project_info.get("directory", ".")
    prefix = "" if directory == "." else f"cd '{directory}' && "

    if project_type == "node":
        lockfile = project_info.get("lockfile")

        if lockfile == "package-lock.json":
            # npm ci stops when package.json and the lockfile disagree.
            install_command = (
                "(npm ci --no-audit --no-fund "
                "|| npm install --no-audit --no-fund)"
            )
        elif lockfile == "yarn.lock":
            install_command = "yarn install --non-interactive"
        elif lockfile == "pnpm-lock.yaml":
            install_command = "pnpm install --no-frozen-lockfile"
        else:
            install_command = "npm install --no-audit --no-fund"

        return prefix + install_command

    if project_type == "python":
        framework = project_info.get("framework")

        if framework == "django":
            return (
                prefix
                + "if [ -f requirements.txt ]; then "
                + "python3 -m venv .venv && "
                + ".venv/bin/pip install -r requirements.txt; fi"
            )

        return (
            prefix
            + "if [ -f requirements.txt ]; then "
            + "python3 -m venv .venv && "
            + ".venv/bin/pip install -r requirements.txt; "
            + "elif [ -f pyproject.toml ]; then "
            + "python3 -m venv .venv && "
            + ".venv/bin/pip install .; "
            + "fi"
        )

    return None


def install_dependencies(
    manager,
    sandbox_id: str,
    project_info: dict[str, Any],
) -> dict[str, Any]:
    """
    Install dependencies independently for every detected application.
    """

    applications = project_info.get("applications")

    if not applications:
        applications = [project_info]

    results = []

    for application in applications:
        command = get_install_command(application)

        if command is None:
            results.append({
                "directory": application.get("directory", "."),
                "status": "skipped",
                "output": "No supported dependency installation strategy.",
                "exit_code": None,
                "command": None,
            })
            continue

        try:
            result = manager.execute_command(sandbox_id, command)
            exit_code = result.get("exit_code")

            results.append({
                "directory": application.get("directory", "."),
                "status": "completed" if exit_code == 0 else "failed",
                "output": result.get("output", ""),
                "exit_code": exit_code,
                "command": command,
            })

        except Exception as exc:
            results.append({
                "directory": application.get("directory", "."),
                "status": "failed",
                "output": str(exc),
                "exit_code": 1,
                "command": command,
            })

    statuses = {result["status"] for result in results}

    # "skipped" means there was nothing to install. That is not a failure.
    if "failed" in statuses:
        status = "failed"
    elif "completed" in statuses:
        status = "completed"
    else:
        status = "skipped"

    return {
        "status": status,
        "applications": results,
    }