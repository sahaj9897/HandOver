
import json
from typing import Any


def detect_project(files: list[str]) -> dict[str, Any]:
    """
    Detect the project type using repository file paths.
    """

    file_set = set(files)

    has_package = "package.json" in file_set
    has_requirements = "requirements.txt" in file_set
    has_pyproject = "pyproject.toml" in file_set
    has_manage = "manage.py" in file_set

    if has_package:
        return {
            "type": "node",
            "framework": "react" if any(
                path in file_set
                for path in [
                    "vite.config.js",
                    "vite.config.ts",
                    "vite.config.mjs",
                    "vite.config.mts",
                ]
            ) else "node",
            "install_command": "npm install",
            "start_command": None,
            "package_manager": "npm",
        }

    if has_manage:
        return {
            "type": "python",
            "framework": "django",
            "install_command": (
                "if [ -f requirements.txt ]; then "
                "pip install -r requirements.txt; fi"
            ),
            "start_command": "python manage.py runserver 0.0.0.0:8000",
            "package_manager": "pip",
        }

    if has_requirements or has_pyproject:
        return {
            "type": "python",
            "framework": "python",
            "install_command": (
                "if [ -f requirements.txt ]; then "
                "pip install -r requirements.txt; "
                "elif [ -f pyproject.toml ]; then "
                "pip install .; fi"
            ),
            "start_command": None,
            "package_manager": "pip",
        }

    if "main.py" in file_set or "app.py" in file_set:
        return {
            "type": "python",
            "framework": "python",
            "install_command": None,
            "start_command": None,
            "package_manager": "pip",
        }

    return {
        "type": "unknown",
        "framework": None,
        "install_command": None,
        "start_command": None,
        "package_manager": None,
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
