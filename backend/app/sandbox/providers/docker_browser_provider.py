
import base64
import json
import secrets
import time
from typing import Any
from urllib.error import HTTPError, URLError

import docker
from docker.errors import DockerException, NotFound


class DockerBrowserProvider:
    IMAGE = "handover-browser:1.0.0"
    SERVICE_PORT = 8765

    def __init__(self):
        self.client = docker.from_env()
        self.browsers: dict[str, Any] = {}
        self.tokens: dict[str, str] = {}

    @staticmethod
    def _safe_id(sandbox_id: str) -> str:
        import re

        safe_id = re.sub(
            r"[^a-zA-Z0-9_.-]",
            "-",
            sandbox_id
        )

        if not safe_id or len(safe_id) > 50:
            raise ValueError("Invalid sandbox ID")

        return safe_id

    def _get_browser(self, sandbox_id: str):
        container = self.browsers.get(sandbox_id)

        if container is None:
            raise ValueError(
                f"Browser not started: {sandbox_id}"
            )

        container.reload()

        if container.status != "running":
            raise RuntimeError("Browser container is not running")

        return container

    def start_browser(self, sandbox_id: str) -> str:
        safe_id = self._safe_id(sandbox_id)

        existing = self.browsers.get(sandbox_id)

        if existing is not None:
            existing.reload()

            if existing.status == "running":
                self._call(sandbox_id, "health", {})
                return existing.id

            self.browsers.pop(sandbox_id, None)
            self.tokens.pop(sandbox_id, None)

        task_container = f"handover-task-{safe_id}"
        volume_name = f"handover-workspace-{safe_id}"
        container_name = f"handover-browser-{safe_id}"

        try:
            self.client.containers.get(task_container)
            volume = self.client.volumes.get(volume_name)
            self.client.images.get(self.IMAGE)
        except NotFound as exc:
            raise ValueError(
                "Create the task sandbox and build the browser "
                "image before starting the browser."
            ) from exc

        token = secrets.token_urlsafe(32)
        container = None

        try:
            container = self.client.containers.run(
                image=self.IMAGE,
                detach=True,
                name=container_name,
                init=True,
                environment={
                    "HANDOVER_BROWSER_TOKEN": token
                },
                # Share the task container's network, so "localhost" in the
                # browser is the sandbox. Frontends that call a hardcoded
                # http://localhost:8000 then work as on a developer's PC.
                network_mode=f"container:{task_container}",
                volumes={
                    volume.name: {
                        "bind": "/workspace",
                        "mode": "rw"
                    }
                },
                working_dir="/workspace",
                mem_limit="1g",
                cpu_period=100000,
                cpu_quota=50000,
                shm_size="1gb",
                pids_limit=256,
                cap_drop=["ALL"],
                security_opt=["no-new-privileges:true"]
            )

            self.browsers[sandbox_id] = container
            self.tokens[sandbox_id] = token

            # Wait until Chromium and the service are ready.
            deadline = time.monotonic() + 45
            last_error = None

            while time.monotonic() < deadline:
                container.reload()

                if container.status != "running":
                    logs = container.logs(
                        tail=100
                    ).decode("utf-8", errors="replace")

                    raise RuntimeError(
                        "Browser container stopped during startup:\n"
                        + logs
                    )

                try:
                    self._call(sandbox_id, "health", {})
                    return container.id
                except Exception as exc:
                    last_error = exc
                    time.sleep(1)

            raise RuntimeError(
                f"Browser service did not become ready: {last_error}"
            )

        except Exception:
            self.browsers.pop(sandbox_id, None)
            self.tokens.pop(sandbox_id, None)

            if container is not None:
                try:
                    container.remove(force=True)
                except Exception:
                    pass

            raise

    def _call(
        self,
        sandbox_id: str,
        action: str,
        data: dict[str, Any]
    ) -> dict[str, Any]:

        container = self._get_browser(sandbox_id)
        token = self.tokens.get(sandbox_id)

        if not token:
            raise RuntimeError("Browser authentication token missing")

        payload = base64.b64encode(
            json.dumps(data).encode("utf-8")
        ).decode("ascii")

        # This small client runs inside the browser container.
        client_script = """
import base64
import json
import os
import sys
import urllib.request
import urllib.error

action = sys.argv[1]
payload = json.loads(
    base64.b64decode(sys.argv[2]).decode("utf-8")
)

request = urllib.request.Request(
    f"http://127.0.0.1:8765/action/{action}",
    data=json.dumps(payload).encode("utf-8"),
    headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer "
            + os.environ["HANDOVER_BROWSER_TOKEN"]
    },
    method="POST"
)

try:
    with urllib.request.urlopen(request, timeout=40) as response:
        print(response.read().decode("utf-8"))
except urllib.error.HTTPError as exc:
    print(exc.read().decode("utf-8"), file=sys.stderr)
    sys.exit(1)
except Exception as exc:
    print(str(exc), file=sys.stderr)
    sys.exit(1)
"""

        result = container.exec_run(
            [
                "python",
                "-c",
                client_script,
                action,
                payload
            ],
            demux=False
        )

        output = result.output

        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")

        if result.exit_code != 0:
            raise RuntimeError(
                f"Browser action '{action}' failed:\n{output}"
            )

        try:
            response = json.loads(output)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"Invalid browser service response: {output}"
            ) from exc

        return response["result"]

    def navigate(
        self,
        sandbox_id: str,
        url: str
    ) -> dict[str, Any]:
        return self._call(
            sandbox_id,
            "navigate",
            {"url": url}
        )

    def click(
        self,
        sandbox_id: str,
        selector: str
    ) -> dict[str, Any]:
        return self._call(
            sandbox_id,
            "click",
            {"selector": selector}
        )

    def fill(
        self,
        sandbox_id: str,
        selector: str,
        value: str
    ) -> dict[str, Any]:
        return self._call(
            sandbox_id,
            "fill",
            {
                "selector": selector,
                "value": value
            }
        )

    def screenshot(
        self,
        sandbox_id: str,
        filename: str = "page.png",
        full_page: bool = True
    ) -> dict[str, Any]:
        return self._call(
            sandbox_id,
            "screenshot",
            {
                "filename": filename,
                "full_page": full_page
            }
        )

    def get_page_content(
        self,
        sandbox_id: str
    ) -> dict[str, Any]:
        return self._call(sandbox_id, "content", {})

    def get_console_logs(
        self,
        sandbox_id: str
    ) -> list[str]:
        result = self._call(
            sandbox_id,
            "console_logs",
            {}
        )
        return result["logs"]

    def get_page_errors(
        self,
        sandbox_id: str
    ) -> list[str]:
        result = self._call(
            sandbox_id,
            "page_errors",
            {}
        )
        return result["errors"]

    def close_browser(self, sandbox_id: str) -> None:
        if sandbox_id not in self.browsers:
            return

        self._call(sandbox_id, "close_browser", {})


    def terminate_browser(self, sandbox_id: str) -> None:
        safe_id = self._safe_id(sandbox_id)

        # Remove any locally tracked browser information.
        container = self.browsers.pop(sandbox_id, None)
        self.tokens.pop(sandbox_id, None)

        # A new provider instance may not know about the container.
        # Look it up using its deterministic Docker name.
        if container is None:
            container_name = f"handover-browser-{safe_id}"

            try:
                container = self.client.containers.get(container_name)
            except NotFound:
                container = None

        # Stop and remove the browser container.
        if container is not None:
            try:
                container.remove(force=True, v=True)
                print(
                    f"Browser container removed: "
                    f"handover-browser-{safe_id}"
                )
            except NotFound:
                pass
            except DockerException as exc:
                raise RuntimeError(
                    f"Failed to remove browser container: {exc}"
                ) from exc
