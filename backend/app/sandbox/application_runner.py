
import json
import shlex
import time
import re
from pathlib import PurePosixPath
from typing import Any


class ApplicationRunner:

    def __init__(self, manager):
        self.manager = manager

    def get_start_config(
        self,
        project_info: dict[str, Any],
        package_json: str | None = None,
        port: int | None = None,
    ):
        project_type = project_info.get("type")
        framework = project_info.get("framework")

        if project_type == "node":

            if not package_json:
                raise ValueError("package.json content is required")

            try:
                package = json.loads(package_json)
            except json.JSONDecodeError:
                raise ValueError("Invalid package.json")

            scripts = package.get("scripts", {})

            if not isinstance(scripts, dict):
                raise ValueError("Invalid package.json scripts")

            dependencies = {
                **package.get("dependencies", {}),
                **package.get("devDependencies", {}),
            }

            # Detect the actual framework from package dependencies.
            if "vite" in dependencies:
                framework = "vite"
            elif "next" in dependencies:
                framework = "next"
            elif "react-scripts" in dependencies:
                framework = "cra"

            # Select an available startup script.
            if "dev" in scripts:
                script = "dev"
            elif "start" in scripts:
                script = "start"
            else:
                raise ValueError(
                    "No supported dev or start script found"
                )

            package_manager = project_info.get(
                "package_manager",
                "npm",
            )

            if package_manager == "yarn":
                base_command = f"yarn {script}"
            elif package_manager == "pnpm":
                base_command = f"pnpm run {script}"
            else:
                base_command = f"npm run {script}"

            if port is None:
                if framework == "vite":
                    port = 5173
                else:
                    port = 3000

            # Use framework-specific host arguments.
            if framework == "vite":
                command = (
                    f"{base_command} -- "
                    f"--host 0.0.0.0 --port {port}"
                )

            elif framework == "next":
                command = (
                    f"{base_command} -- "
                    f"--hostname 0.0.0.0 --port {port}"
                )

            elif framework == "cra":
                command = base_command

            else:
                # Generic Node applications receive HOST and PORT
                # environment variables instead of framework flags.
                command = base_command

            return command, port, framework

        if project_type == "python" and framework == "django":
            port = port or 8000

            return (
                f"python manage.py runserver 0.0.0.0:{port}",
                port,
                framework,
            )

        raise ValueError(
            f"Automatic startup is not configured for: {project_type}"
        )


    def start(
        self,
        sandbox_id: str,
        project_info: dict[str, Any],
        package_json: str | None = None,
        timeout: int = 60,
        port: int | None = None,
    ):

        command, port, framework = self.get_start_config(
            project_info,
            package_json,
            port,
        )

        directory = project_info.get("directory", ".")

        # Apply environment variables directly to the application command.
        if project_info.get("type") == "node":
            command = (
                f"HOST=0.0.0.0 PORT={port} {command}"
            )

        # Change directory before executing the application command.
        if directory != ".":
            working_directory = shlex.quote(directory)
            command = f"cd {working_directory} && {command}"

        safe_command = shlex.quote(command)

        safe_directory = re.sub(
            r"[^a-zA-Z0-9_.-]",
            "-",
            directory,
        )

        log_file = f"/tmp/handover-app-{safe_directory}.log"

        launch_command = (
            f"nohup sh -c {safe_command} "
            f"> {log_file} 2>&1 "
            "< /dev/null & echo $!"
        )

        launch_result = self.manager.execute_command(
            sandbox_id,
            launch_command,
        )

        if launch_result.get("exit_code") != 0:
            raise RuntimeError(
                "Application startup failed:\n"
                + launch_result.get("output", "")
            )

        safe_id = re.sub(
            r"[^a-zA-Z0-9_.-]",
            "-",
            sandbox_id,
        )

        browser_url = (
            f"http://handover-task-{safe_id}:{port}"
        )

        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:

            health_result = self.manager.execute_command(
                sandbox_id,
                (
                    "python -c "
                    f"\"import urllib.request; "
                    f"urllib.request.urlopen("
                    f"'http://127.0.0.1:{port}', timeout=3)\""
                ),
            )

            if health_result.get("exit_code") == 0:
                return {
                    "status": "running",
                    "url": browser_url,
                    "port": port,
                    "directory": directory,
                    "start_command": command,
                }

            time.sleep(2)

        logs = self.manager.execute_command(
            sandbox_id,
            f"cat {shlex.quote(log_file)} 2>/dev/null || true",
        )

        raise RuntimeError(
            f"Application in '{directory}' did not become ready.\n"
            f"Startup logs:\n{logs.get('output', '')}"
        )

    def start_multiple(
        self,
        sandbox_id: str,
        applications: list[dict[str, Any]],
        timeout: int = 60,
    ):
        """
        Start multiple detected applications independently.
        """

        results = []

        for index, application in enumerate(applications):

            if application.get("type") != "node":
                results.append({
                    "directory": application.get("directory", "."),
                    "status": "skipped",
                    "url": None,
                    "error": "Multi-application startup currently supports Node applications only.",
                })
                continue

            directory = application.get("directory", ".")

            package_path = str(
                PurePosixPath(directory) / "package.json"
            )

            package_json = self.manager.read_file(
                sandbox_id,
                package_path,
            )

            # Vite normally uses 5173. Other Node applications
            # default to 3000. Avoid assigning the same port twice.
            framework = application.get("framework")

            if framework == "vite":
                preferred_port = 5173
            else:
                preferred_port = 3000

            used_ports = {
                result["port"]
                for result in results
                if result.get("status") == "running"
            }

            port = preferred_port

            while port in used_ports:
                port += 1

            try:
                result = self.start(
                    sandbox_id=sandbox_id,
                    project_info=application,
                    package_json=package_json,
                    timeout=timeout,
                    port=port,
                )

                results.append(result)

            except Exception as exc:
                results.append({
                    "directory": directory,
                    "status": "failed",
                    "port": port,
                    "url": None,
                    "error": str(exc),
                })

        overall_status = (
            "running"
            if results and all(
                result["status"] == "running"
                for result in results
            )
            else "failed"
        )

        return {
            "status": overall_status,
            "applications": results,
        }
