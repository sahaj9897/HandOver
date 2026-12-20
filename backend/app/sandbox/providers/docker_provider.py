
import base64
import re
import socket
import threading
import time
import uuid

from pathlib import PurePosixPath
from typing import Any

import docker
from docker.errors import DockerException, NotFound

from app.core.config import settings
from app.sandbox.base import SandboxProvider


class DockerProvider(SandboxProvider):

    def __init__(self):
        self.client = docker.from_env()

        self.sandboxes: dict[str, Any] = {}

        # sandbox_id -> shell_id -> session information
        self.shells: dict[str, dict[str, dict[str, Any]]] = {}

        self.lock = threading.RLock()

    # --------------------------------------------------
    # INTERNAL HELPERS
    # --------------------------------------------------

    def _get_container(self, sandbox_id: str):

        container = self.sandboxes.get(sandbox_id)

        if container is None:
            raise ValueError(f"Sandbox not found: {sandbox_id}")

        container.reload()

        if container.status != "running":
            raise RuntimeError(
                f"Sandbox is not running: {sandbox_id}"
            )

        return container

    def _validate_path(self, path: str) -> PurePosixPath:

        file_path = PurePosixPath(path)

        if (
            not path
            or file_path.is_absolute()
            or ".." in file_path.parts
            or not file_path.parts
        ):
            raise ValueError("Invalid workspace path")

        return file_path

    def _get_shell(self, sandbox_id: str, shell_id: str):

        sessions = self.shells.get(sandbox_id, {})
        session = sessions.get(shell_id)

        if session is None:
            raise ValueError(f"Shell not found: {shell_id}")

        if session["closed"]:
            raise RuntimeError(f"Shell is closed: {shell_id}")

        return session


    # --------------------------------------------------
    # BACKGROUND OUTPUT READER
    # --------------------------------------------------

    def _reader(self, session: dict[str, Any]) -> None:
        """
        Continuously read output from a persistent Docker shell.
        Handles Windows named-pipe disconnections gracefully.
        """
        raw_socket = session["socket"]
        condition = session["condition"]

        try:
            while not session["stop_reader"]:
                try:
                    data = raw_socket.recv(4096)
                except Exception:
                    # Windows may raise pywintypes.error
                    # when a Docker named pipe is closed.
                    break

                if not data:
                    break

                with condition:
                    session["buffer"].append(
                        data.decode("utf-8", errors="replace")
                    )
                    condition.notify_all()

        finally:
            with condition:
                session["reader_stopped"] = True
                condition.notify_all()

    # --------------------------------------------------
    # CREATE SANDBOX
    # --------------------------------------------------


    def create(self, sandbox_id: str):
        """
        Create an isolated task container with:
        - A persistent Docker volume for its workspace.
        - A dedicated Docker network for browser communication.
        """

        safe_id = re.sub(r"[^a-zA-Z0-9_.-]", "-", sandbox_id)

        if not safe_id or len(safe_id) > 50:
            raise ValueError("Invalid sandbox ID")

        volume_name = f"handover-workspace-{safe_id}"
        network_name = f"handover-network-{safe_id}"
        container_name = f"handover-task-{safe_id}"

        with self.lock:
            if sandbox_id in self.sandboxes:
                raise ValueError(f"Sandbox already exists: {sandbox_id}")

            volume = None
            network = None
            container = None

            try:
                volume = self.client.volumes.create(
                    name=volume_name
                )

                network = self.client.networks.create(
                    name=network_name,
                    driver="bridge",
                    internal=False
                )

                container = self.client.containers.run(
                    image="handover-task:1.0.0",
                    command="sleep infinity",
                    detach=True,
                    name=container_name,
                    mem_limit=settings.SANDBOX_MEMORY,
                    cpu_period=100000,
                    cpu_quota=int(settings.SANDBOX_CPUS * 100000),
                    network=network.name,
                     
                    volumes={
                        volume.name: {
                            "bind": "/workspace",
                            "mode": "rw"
                        }
                    },
                    working_dir="/workspace"
                )

                self.sandboxes[sandbox_id] = container
                self.shells[sandbox_id] = {}

                return container.id

            except Exception:
                if container is not None:
                    try:
                        container.remove(force=True)
                    except Exception:
                        pass

                if network is not None:
                    try:
                        network.remove()
                    except Exception:
                        pass

                if volume is not None:
                    try:
                        volume.remove(force=True)
                    except Exception:
                        pass

                raise

    # --------------------------------------------------
    # ONE-TIME COMMAND EXECUTION
    # --------------------------------------------------

    def execute_command(
        self,
        sandbox_id: str,
        command: str
    ) -> dict[str, Any]:

        container = self._get_container(sandbox_id)

        result = container.exec_run(
            ["sh", "-c", command],
            workdir="/workspace",
            demux=False
        )

        output = result.output

        if isinstance(output, bytes):
            output = output.decode(
                "utf-8",
                errors="replace"
            )

        return {
            "exit_code": result.exit_code,
            "output": output
        }

    # --------------------------------------------------
    # START PERSISTENT SHELL
    # --------------------------------------------------

    def start_shell(self, sandbox_id: str) -> str:

        container = self._get_container(sandbox_id)

        exec_info = self.client.api.exec_create(
            container.id,

            # Disable terminal echo before starting
            # the interactive shell.
            cmd=[
                "sh",
                "-c",
                "stty -echo; exec sh -i"
            ],

            stdin=True,
            tty=True,
            stdout=True,
            stderr=True,
            workdir="/workspace"
        )

        exec_id = exec_info["Id"]

        stream = self.client.api.exec_start(
            exec_id,
            socket=True,
            tty=True
        )

        # Docker SDK may return a socket wrapper.
        raw_socket = getattr(stream, "_sock", stream)

        if not hasattr(raw_socket, "recv"):
            stream.close()
            raise RuntimeError(
                "Could not obtain Docker shell socket"
            )

        shell_id = f"shell-{uuid.uuid4().hex[:12]}"

        session = {
            "exec_id": exec_id,
            "stream": stream,
            "socket": raw_socket,

            "buffer": [],

            "condition": threading.Condition(),
            "command_lock": threading.Lock(),

            "closed": False,
            "stop_reader": False,
            "reader_stopped": False,

            "reader_thread": None
        }

        reader_thread = threading.Thread(
            target=self._reader,
            args=(session,),
            daemon=True
        )

        session["reader_thread"] = reader_thread

        with self.lock:

            self.shells.setdefault(
                sandbox_id,
                {}
            )

            self.shells[sandbox_id][shell_id] = session

        reader_thread.start()

        return shell_id

    # --------------------------------------------------
    # SEND COMMAND TO EXISTING SHELL
    # --------------------------------------------------

    def send_to_shell(
        self,
        sandbox_id: str,
        shell_id: str,
        command: str,
        timeout: int = 30
    ) -> dict[str, Any]:

        if not command or not command.strip():
            raise ValueError("Command cannot be empty")

        if timeout <= 0:
            raise ValueError("Timeout must be positive")

        session = self._get_shell(
            sandbox_id,
            shell_id
        )

        # Prevent two commands from overlapping
        # in the same terminal.
        with session["command_lock"]:

            marker = (
                f"__HANDOVER_DONE_{uuid.uuid4().hex}__"
            )

            payload = (
                command
                + "\n"
                + f"__handover_exit=$?; "
                  f"printf '\\n{marker}:%s\\n' "
                  '"$__handover_exit"'
                + "\n"
            )

            # Clear previous output.
            with session["condition"]:
                session["buffer"].clear()

            try:

                session["socket"].sendall(
                    payload.encode("utf-8")
                )

            except OSError as exc:

                raise RuntimeError(
                    "Failed to send command to shell"
                ) from exc

            deadline = time.monotonic() + timeout

            collected = ""

            while True:

                remaining = deadline - time.monotonic()

                if remaining <= 0:

                    return {
                        "exit_code": None,
                        "output": collected,
                        "timed_out": True
                    }

                with session["condition"]:

                    if session["buffer"]:

                        collected += "".join(
                            session["buffer"]
                        )

                        session["buffer"].clear()

                    match = re.search(
                        re.escape(marker) + r":(-?\d+)",
                        collected
                    )

                    if match:

                        output = collected[
                            :match.start()
                        ].strip("\r\n")

                        return {
                            "exit_code": int(match.group(1)),
                            "output": output,
                            "timed_out": False
                        }

                    if session["reader_stopped"]:

                        return {
                            "exit_code": None,
                            "output": collected,
                            "timed_out": False
                        }

                    session["condition"].wait(
                        timeout=min(remaining, 0.2)
                    )

    # --------------------------------------------------
    # READ AVAILABLE SHELL OUTPUT
    # --------------------------------------------------

    def read_shell_output(
        self,
        sandbox_id: str,
        shell_id: str
    ) -> str:

        session = self._get_shell(
            sandbox_id,
            shell_id
        )

        with session["condition"]:

            output = "".join(session["buffer"])
            session["buffer"].clear()

        return output

    # --------------------------------------------------
    # LIST ACTIVE SHELLS
    # --------------------------------------------------

    def list_shells(self, sandbox_id: str) -> list[str]:

        return [
            shell_id
            for shell_id, session
            in self.shells.get(sandbox_id, {}).items()
            if not session["closed"]
        ]

    # --------------------------------------------------
    # CLOSE ONE SHELL
    # --------------------------------------------------

    def close_shell(
        self,
        sandbox_id: str,
        shell_id: str
    ) -> None:

        session = self.shells.get(
            sandbox_id,
            {}
        ).get(shell_id)

        if session is None or session["closed"]:
            return

        session["closed"] = True
        session["stop_reader"] = True

        try:

            session["socket"].shutdown(
                socket.SHUT_RDWR
            )

        except OSError:
            pass

        try:

            session["stream"].close()

        except Exception:
            pass

        thread = session["reader_thread"]

        if thread and thread.is_alive():
            thread.join(timeout=2)

        self.shells[sandbox_id].pop(
            shell_id,
            None
        )

    # --------------------------------------------------
    # WRITE FILE
    # --------------------------------------------------

    def write_file(
        self,
        sandbox_id: str,
        path: str,
        content: str
    ) -> None:

        container = self._get_container(sandbox_id)

        file_path = self._validate_path(path)

        full_path = f"/workspace/{file_path}"

        encoded_content = base64.b64encode(
            content.encode("utf-8")
        ).decode("ascii")

        script = (
            "import os, base64; "
            f"path = {full_path!r}; "
            f"data = {encoded_content!r}; "
            "os.makedirs(os.path.dirname(path), exist_ok=True); "
            "open(path, 'wb').write(base64.b64decode(data))"
        )

        result = container.exec_run(
            ["python", "-c", script]
        )

        if result.exit_code != 0:

            raise RuntimeError(
                result.output.decode(
                    "utf-8",
                    errors="replace"
                )
            )

    # --------------------------------------------------
    # READ FILE
    # --------------------------------------------------

    def read_file(
        self,
        sandbox_id: str,
        path: str
    ) -> str:

        container = self._get_container(sandbox_id)

        file_path = self._validate_path(path)

        full_path = f"/workspace/{file_path}"

        script = (
            "import sys; "
            "print(open(sys.argv[1], encoding='utf-8').read(), end='')"
        )

        result = container.exec_run(
            ["python", "-c", script, full_path]
        )

        if result.exit_code != 0:

            raise RuntimeError(
                result.output.decode(
                    "utf-8",
                    errors="replace"
                )
            )

        return result.output.decode("utf-8")

    # --------------------------------------------------
    # TERMINATE SANDBOX
    # --------------------------------------------------


    def terminate(self, sandbox_id: str) -> None:
        safe_id = re.sub(r"[^a-zA-Z0-9_.-]", "-", sandbox_id)

        # 1. Close persistent shells tracked by this provider.
        with self.lock:
            shell_ids = list(
                self.shells.get(sandbox_id, {}).keys()
            )

        for shell_id in shell_ids:
            try:
                self.close_shell(sandbox_id, shell_id)
            except Exception as exc:
                print(f"Shell cleanup warning: {exc}")

        # 2. Find the task container.
        # It may not exist in this provider's in-memory dictionary
        # if cleanup is running from a newly created SandboxManager.
        with self.lock:
            container = self.sandboxes.pop(sandbox_id, None)
            self.shells.pop(sandbox_id, None)

        if container is None:
            container_name = f"handover-task-{safe_id}"
            try:
                container = self.client.containers.get(container_name)
            except NotFound:
                container = None

        # 3. Stop and remove the task container.
        if container is not None:
            try:
                container.remove(force=True, v=True)
                print(f"Task container removed: handover-task-{safe_id}")
            except NotFound:
                pass
            except Exception as exc:
                print(f"Task container cleanup warning: {exc}")

        # 4. Remove the task-specific network.
        network_name = f"handover-network-{safe_id}"

        try:
            network = self.client.networks.get(network_name)
            network.reload()

            for endpoint in list(
                network.attrs.get("Containers", {}).keys()
            ):
                try:
                    network.disconnect(endpoint, force=True)
                except NotFound:
                    pass
                except Exception as exc:
                    print(
                        f"Network endpoint cleanup warning "
                        f"for {endpoint}: {exc}"
                    )

            network.remove()

        except NotFound:
            pass
        except Exception as exc:
            print(f"Network cleanup warning: {exc}")

        # 5. Remove the workspace volume after container removal.
        try:
            volume = self.client.volumes.get(
                f"handover-workspace-{safe_id}"
            )
            volume.remove(force=True)
            print(f"Workspace volume removed: handover-workspace-{safe_id}")

        except NotFound:
            pass
        except Exception as exc:
            print(f"Volume cleanup warning: {exc}")
