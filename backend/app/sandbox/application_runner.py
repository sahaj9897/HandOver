
import shlex
import time
import re
from typing import Any

from app.sandbox.project_detector import detect_node_start_command


class ApplicationRunner:

    def __init__(self, manager):
        self.manager = manager

    def get_start_config(
        self,
        project_info: dict[str, Any],
        package_json: str | None = None,
    ):

        project_type = project_info.get("type")
        framework = project_info.get("framework")

        if project_type == "node":

            if not package_json:
                raise ValueError("package.json content is required")

            command = detect_node_start_command(package_json)

            if not command:
                raise ValueError(
                    "No supported dev or start script found"
                )

            port = 5173 if framework == "react" else 3000

            return command, port

        if project_type == "python" and framework == "django":
            return (
                "python manage.py runserver 0.0.0.0:8000",
                8000,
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
    ):

        command, port = self.get_start_config(
            project_info,
            package_json,
        )

        # Ensure the server listens on all container interfaces.
        if project_info.get("type") == "node":
            command = f"HOST=0.0.0.0 {command}"

        safe_command = shlex.quote(command)

        launch_command = (
            f"nohup sh -c {safe_command} "
            "> /tmp/handover-app.log 2>&1 "
            "< /dev/null & echo $!"
        )

        launch_result = self.manager.execute_command(
            sandbox_id,
            launch_command,
        )

        if launch_result.get("exit_code") != 0:
            raise RuntimeError(
                f"Application startup failed: {launch_result.get('output')}"
            )

        safe_id = re.sub(r"[^a-zA-Z0-9_.-]", "-", sandbox_id)

        url = f"http://handover-task-{safe_id}:{port}"

        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:

            health_result = self.manager.execute_command(
                sandbox_id,
                (
                    "python -c "
                    f"\"import urllib.request; "
                    f"urllib.request.urlopen('{url}', timeout=3)\""
                ),
            )

            if health_result.get("exit_code") == 0:
                return {
                    "status": "running",
                    "url": url,
                    "port": port,
                    "start_command": command,
                }

            time.sleep(2)

        logs = self.manager.execute_command(
            sandbox_id,
            "cat /tmp/handover-app.log 2>/dev/null || true",
        )

        raise RuntimeError(
            "Application did not become ready.\n"
            f"Startup logs:\n{logs.get('output', '')}"
        )
