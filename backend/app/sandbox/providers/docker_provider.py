import docker
from docker.errors import DockerException, NotFound
import base64
from pathlib import PurePosixPath

from app.sandbox.base import SandboxProvider

class DockerProvider(SandboxProvider):
    def __init__(self):
        self.client = docker.from_env()
        self.sandboxes = {}

    def create(self, sandbox_id: str):
        container = self.client.containers.run(
            image="python:3.9-slim",
            command="sleep infinity",
            detach=True,
            name=f"handover-{sandbox_id}",
            mem_limit="512m",
            cpu_period=100000,
            cpu_quota=50000,
            network_disabled=True,
            read_only=False,
            tmpfs={"/workspace":"rw,exec,nosuid,size=256m"},
            working_dir="/workspace",
        )

        self.sandboxes[sandbox_id] = container
        return container.id

    def execute_command(self, sandbox_id: str, command: str):
        container = self.sandboxes[sandbox_id]

        result = container.exec_run(
            ["sh", "-c", command],
            workdir="/workspace",
        )

        return{
            "exit_code":result.exit_code,
            "output":result.output.decode("utf-8",errors="replace"),
        }

    


    def write_file(self, sandbox_id: str, path: str, content: str) -> None:
        container = self.sandboxes[sandbox_id]

        file_path = PurePosixPath(path)

        if file_path.is_absolute() or ".." in file_path.parts or not file_path.parts:
            raise ValueError("Invalid file path")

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
                f"Failed to write file: {result.output.decode(errors='replace')}"
            )

        print("File successfully written:", full_path)




    def read_file(self, sandbox_id: str, path: str) -> str:
        container = self.sandboxes[sandbox_id]

        file_path = PurePosixPath(path)

        if file_path.is_absolute() or ".." in file_path.parts or not file_path.parts:
            raise ValueError("Invalid file path")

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
                f"Failed to read file: {result.output.decode(errors='replace')}"
            )

        return result.output.decode("utf-8")

        

    def terminate(self, sandbox_id:str):
        container = self.sandboxes.pop(sandbox_id,None)

        if container is None:
            return

        try:
            container.remove(force=True)
        except NotFound:
            pass
        except DockerException as exc:
            raise RuntimeError(
                f"Failed to terminate sandbox {sandbox_id}: {exc}"
            ) from exc