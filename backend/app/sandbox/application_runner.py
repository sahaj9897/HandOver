
import json
import shlex
import time
import re
from pathlib import PurePosixPath
from app.sandbox.project_detector import detect_node_start_command
from app.sandbox.verifier import PYTHON
from typing import Any

# Runs inside the sandbox. Any HTTP answer, even 404, means "ready".
PROBE_SCRIPT = """
import http.client, json, os, sys
def group_alive(group):
    # A finished process can stay as a zombie ("Z"). That is not alive.
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            fields = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
        except OSError:
            continue
        if fields[2] == group and fields[0] not in "ZX":
            return True
    return False
try:
    alive = group_alive(open(sys.argv[1]).read().strip())
except OSError:
    alive = False
ports = set()
for name in ("/proc/net/tcp", "/proc/net/tcp6"):
    try:
        rows = open(name).read().splitlines()[1:]
    except OSError:
        continue
    for row in rows:
        parts = row.split()
        if parts[3] == "0A":
            ports.add(int(parts[1].split(":")[1], 16))
answering = []
for port in sorted(ports - {8765}):
    try:
        link = http.client.HTTPConnection("localhost", port, timeout=5)
        link.request("GET", "/")
        link.getresponse()
        answering.append(port)
    except Exception:
        pass
print(json.dumps({"alive": alive, "answering": answering}))
"""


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
                f"{PYTHON} manage.py runserver 0.0.0.0:{port}",
                port,
                framework,
            )

        raise ValueError(
            f"Automatic startup is not configured for: {project_type}"
        )

    def stop_all(self, sandbox_id: str) -> None:
        """Stop every app started by the previous attempt."""
        self.manager.execute_command(
            sandbox_id,
            "for f in /tmp/handover-app-*.pid; do "
            '[ -f "$f" ] || continue; pid=$(cat "$f"); '
            "kill -s TERM -- -$pid 2>/dev/null; sleep 1; "
            "kill -s KILL -- -$pid 2>/dev/null; "
            'rm -f "$f"; done; true',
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
        safe_id = re.sub(r"[^a-zA-Z0-9_.-]", "-", sandbox_id)
        hostname = f"handover-task-{safe_id}"

        # Vite blocks unknown hostnames, so allow the container's own name.
        if project_info.get("type") == "node":
            command = (
                f"HOST=0.0.0.0 PORT={port} "
                f"__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS={hostname} "
                f"{command}"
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

        pid_file = f"/tmp/handover-app-{safe_directory}.pid"

        # setsid lets stop_all() end npm, sh and node together.
        launch_command = (
            f"setsid sh -c {safe_command} "
            f"> {log_file} 2>&1 "
            f"< /dev/null & echo $! > {pid_file}"
        )

        ports_before = self._probe(sandbox_id)["answering"]

        launch_result = self.manager.execute_command(
            sandbox_id,
            launch_command,
        )

        if launch_result.get("exit_code") != 0:
            raise RuntimeError(
                "Application startup failed:\n"
                + launch_result.get("output", "")
            )

        deadline = time.monotonic() + timeout
        started = time.monotonic()

        while time.monotonic() < deadline:

            probe = self._probe(sandbox_id, pid_file)
            answering = probe["answering"]
            new_ports = [p for p in answering if p not in ports_before]

            # Some apps ignore PORT. Accept another new port after a while.
            found = port if port in new_ports else None
            if found is None and new_ports and time.monotonic() - started > 6:
                found = new_ports[0]

            if found:
                return {
                    "status": "running",
                    "url": f"http://localhost:{found}",
                    "port": found,
                    "directory": directory,
                    "start_command": command,
                    "log_file": log_file,
                }

            if not probe["alive"]:
                break

            time.sleep(1.5)

        logs = self.manager.execute_command(
            sandbox_id,
            f"tail -c 3000 {shlex.quote(log_file)} 2>/dev/null || true",
        )

        raise RuntimeError(
            f"Application in '{directory}' did not become ready.\n"
            f"Startup logs:\n{logs.get('output', '')}"
        )

    def _probe(self, sandbox_id: str, pid_file: str = "") -> dict[str, Any]:
        """Is the app's process alive, and which local ports answer HTTP?"""
        result = self.manager.execute_command(
            sandbox_id,
            f"python -c {shlex.quote(PROBE_SCRIPT)} {shlex.quote(pid_file)}",
        )
        try:
            return json.loads(result["output"])
        except (ValueError, TypeError):
            return {"alive": True, "answering": []}

    def start_multiple(
        self,
        sandbox_id: str,
        applications: list[dict[str, Any]],
        timeout: int = 90,
        ports: dict[str, int] | None = None,
    ):
        """
        Start multiple detected applications independently.
        """

        results = []

        for application in applications:

            directory = application.get("directory", ".")
            package_json = None
            reason = None

            if application.get("type") == "node":

                package_json = self.manager.read_file(
                    sandbox_id,
                    str(PurePosixPath(directory) / "package.json"),
                )

                if not detect_node_start_command(package_json):
                    reason = "No dev or start script (library)."

            elif application.get("framework") != "django":
                reason = "Automatic startup is not supported."

            # Not startable is normal for libraries. It is not a failure.
            if reason:
                results.append({
                    "directory": directory,
                    "status": "skipped",
                    "port": None,
                    "url": None,
                    "reason": reason,
                })
                continue
            # Vite normally uses 5173. Other Node applications
            # default to 3000. Avoid assigning the same port twice.
            framework = application.get("framework")

            if (ports or {}).get(directory):
                preferred_port = ports[directory]
            elif (
                application.get("build_tool") == "vite"
                or '"vite"' in (package_json or "")
            ):
                preferred_port = 5173
            elif framework == "django":
                preferred_port = 8000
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

        statuses = {result["status"] for result in results}

        if "failed" in statuses:
            overall_status = "failed"
        elif "running" in statuses:
            overall_status = "running"
        else:
            overall_status = "not_started"

        return {
            "status": overall_status,
            "applications": results,
        }
