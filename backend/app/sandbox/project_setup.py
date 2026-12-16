
from typing import Any


def get_install_command(project_info: dict[str, Any]) -> str | None:
    """
    Generate a dependency installation command
    based on detected project type.
    """

    project_type = project_info.get("type")

    if project_type == "node":
        return "npm install --no-audit --no-fund"

    if project_type == "python":

        framework = project_info.get("framework")

        if framework == "django":
            return (
                "if [ -f requirements.txt ]; then "
                "python3 -m venv .venv && "
                ".venv/bin/pip install -r requirements.txt; "
                "fi"
            )

        return (
            "if [ -f requirements.txt ]; then "
            "python3 -m venv .venv && "
            ".venv/bin/pip install -r requirements.txt; "
            "elif [ -f pyproject.toml ]; then "
            "python3 -m venv .venv && "
            ".venv/bin/pip install .; "
            "fi"
        )

    return None


def install_dependencies(
    manager,
    sandbox_id: str,
    project_info: dict[str, Any],
) -> dict[str, Any]:
    """
    Install project dependencies inside Docker.
    """

    command = get_install_command(project_info)

    if command is None:
        return {
            "status": "skipped",
            "output": "No supported dependency installation strategy.",
            "exit_code": None,
        }

    try:
        result = manager.execute_command(
            sandbox_id,
            command,
        )

        exit_code = result.get("exit_code")

        return {
            "status": "completed" if exit_code == 0 else "failed",
            "output": result.get("output", ""),
            "exit_code": exit_code,
            "command": command,
        }

    except Exception as exc:
        return {
            "status": "failed",
            "output": str(exc),
            "exit_code": 1,
            "command": command,
        }
