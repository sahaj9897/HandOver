
import json
from pathlib import PurePosixPath
from typing import Any


def detect_project(files: list[str]) -> dict[str, Any]:
    """
    Detect applications in a repository, including nested applications.
    """

    file_set = set(files)

    # Find every Node.js application.
    node_applications = []

    for path in sorted(file_set):
        if PurePosixPath(path).name != "package.json":
            continue

        directory = str(PurePosixPath(path).parent)

        if directory == ".":
            directory = "."

        def exists_in_directory(name: str) -> bool:
            return (
                f"{directory}/{name}" in file_set
                if directory != "."
                else name in file_set
            )

        if exists_in_directory("package-lock.json"):
            lockfile = "package-lock.json"
        elif exists_in_directory("yarn.lock"):
            lockfile = "yarn.lock"
        elif exists_in_directory("pnpm-lock.yaml"):
            lockfile = "pnpm-lock.yaml"
        else:
            lockfile = None

        # Detect the build tool independently from the framework.
        build_tool = None

        if any(
            exists_in_directory(name)
            for name in (
                "vite.config.js",
                "vite.config.ts",
                "vite.config.mjs",
                "vite.config.mts",
            )
        ):
            build_tool = "vite"

        # Infer React from conventional React application entry files.
        is_react = any(
            exists_in_directory(name)
            for name in (
                "src/App.jsx",
                "src/App.tsx",
                "src/App.js",
                "src/App.ts",
                "App.jsx",
                "App.tsx",
            )
        )

        framework = "react" if is_react else (build_tool or "node")

        node_applications.append({
            "type": "node",
            "framework": framework,
            "build_tool": build_tool,
            "directory": directory,
            "package_manager": "npm",
            "lockfile": lockfile,
        })

    # Find Python applications using their existing root-level conventions.
    # Find every Python application, including subfolders like backend/.
    python_markers = {"manage.py", "requirements.txt", "pyproject.toml"}

    python_directories = sorted(
        {
            str(PurePosixPath(path).parent)
            for path in file_set
            if PurePosixPath(path).name in python_markers
        },
        key=lambda d: (0 if d == "." else d.count("/") + 1, d),
    )

    python_applications = []

    for directory in python_directories:

        # Skip folders inside an already detected Python application.
        if any(
            app["directory"] == "."
            or directory.startswith(app["directory"] + "/")
            for app in python_applications
        ):
            continue

        prefix = "" if directory == "." else f"{directory}/"

        python_applications.append({
            "type": "python",
            "framework": (
                "django"
                if f"{prefix}manage.py" in file_set
                else "python"
            ),
            "directory": directory,
            "package_manager": "pip",
        })

    applications = node_applications + python_applications

    # Preserve the existing project information for single applications.
    if len(applications) == 1:
        application = applications[0]

        return {
            **application,
            "install_command": None,
            "start_command": None,
            "applications": applications,
        }

    if len(applications) > 1:
        return {
            "type": "multi",
            "framework": None,
            "install_command": None,
            "start_command": None,
            "package_manager": None,
            "applications": applications,
        }

    if "main.py" in file_set or "app.py" in file_set:
        return {
            "type": "python",
            "framework": "python",
            "directory": ".",
            "install_command": None,
            "start_command": None,
            "package_manager": "pip",
            "applications": [],
        }

    return {
        "type": "unknown",
        "framework": None,
        "install_command": None,
        "start_command": None,
        "package_manager": None,
        "applications": [],
    }


def detect_node_start_command(package_json: str) -> str | None:
    """
    Select a start script from package.json.
    """

    try:
        package = json.loads(package_json)
    except json.JSONDecodeError:
        raise ValueError("Invalid package.json")

    scripts = package.get("scripts", {})

    if not isinstance(scripts, dict):
        return None

    if "dev" in scripts:
        return "npm run dev -- --host 0.0.0.0"

    if "start" in scripts:
        return "npm start"

    return None
