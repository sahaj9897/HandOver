
import json
from pathlib import PurePosixPath
from typing import Any


def get_test_command(
    manager,
    sandbox_id: str,
    project_info: dict[str, Any],
    files: list[str],
) -> tuple[str | None, str]:

    project_type = project_info.get("type")

    working_directory = project_info.get(
        "working_directory",
        ".",
    )

    if project_type == "node":

        package_path = (
            "package.json"
            if working_directory == "."
            else f"{working_directory}/package.json"
        )

        package_json = manager.read_file(
            sandbox_id,
            package_path,
        )

        package = json.loads(package_json)

        scripts = package.get("scripts", {})

        test_script = scripts.get("test")

        if not test_script:
            return (
                None,
                "No test script exists in package.json.",
            )

        if "no test specified" in test_script.lower():
            return (
                None,
                "The package.json test script is only a placeholder.",
            )

        package_manager = project_info.get(
            "package_manager",
            "npm",
        )

        if package_manager == "pnpm":
            command = "corepack pnpm test"

        elif package_manager == "yarn":
            command = "corepack yarn test"

        else:
            command = "CI=true npm test"

        return (
            f"cd {working_directory} && {command}",
            "Node test script found.",
        )

    if project_type == "python":

        test_files = [
            path
            for path in files
            if (
                PurePosixPath(path).name.startswith("test_")
                or PurePosixPath(path).name.endswith("_test.py")
            )
            and (
                working_directory == "."
                or path.startswith(
                    working_directory.rstrip("/") + "/"
                )
            )
        ]

        if not test_files:
            return (
                None,
                "No Python test files were detected.",
            )

        return (
            f"cd {working_directory} && "
            ".venv/bin/python -m pytest -q",
            "Python test files detected.",
        )

    return (
        None,
        f"No test strategy is configured for {project_type}.",
    )


def run_project_tests(
    manager,
    sandbox_id: str,
    project_info: dict[str, Any],
    files: list[str],
) -> dict[str, Any]:

    try:

        command, reason = get_test_command(
            manager,
            sandbox_id,
            project_info,
            files,
        )

        if command is None:
            return {
                "status": "skipped",
                "exit_code": None,
                "command": None,
                "output": reason,
            }

        result = manager.execute_command(
            sandbox_id,
            command,
        )

        exit_code = result.get("exit_code")

        return {
            "status": (
                "passed"
                if exit_code == 0
                else "failed"
            ),
            "exit_code": exit_code,
            "command": command,
            "output": result.get("output", ""),
        }

    except Exception as exc:

        return {
            "status": "failed",
            "exit_code": 1,
            "command": None,
            "output": str(exc),
        }
