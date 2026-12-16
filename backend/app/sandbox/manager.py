from typing import Any

from app.sandbox.base import SandboxProvider
from app.sandbox.providers.docker_provider import DockerProvider

class SandboxManager:
    def __init__(self, provider: SandboxProvider = None):
        self.provider = provider or DockerProvider()

    def create_sandbox(self, sandbox_id: str) -> str:
        return self.provider.create(sandbox_id)

    def execute_command(self, sandbox_id: str, command: str) -> dict[str, Any]:
        return self.provider.execute_command(sandbox_id, command)

    def write_file(self, sandbox_id: str, path: str, content: str) -> None:
        return self.provider.write_file(sandbox_id, path, content)

    def read_file(self, sandbox_id: str, path: str) -> str:
        return self.provider.read_file(sandbox_id, path)

    def terminate_sandbox(self, sandbox_id: str) -> None:
        return self.provider.terminate(sandbox_id)