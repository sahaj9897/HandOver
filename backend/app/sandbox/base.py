
from abc import ABC, abstractmethod
from typing import Any


class SandboxProvider(ABC):
    """Common interface for sandbox providers."""

    @abstractmethod
    def create(self, sandbox_id: str) -> Any:
        """Create a sandbox."""
        pass

    @abstractmethod
    def execute_command(self, sandbox_id: str, command: str) -> dict[str, Any]:
        """Execute a one-time command."""
        pass

    @abstractmethod
    def start_shell(self, sandbox_id: str) -> str:
        """Start a persistent shell and return its ID."""
        pass

    @abstractmethod
    def send_to_shell(
        self,
        sandbox_id: str,
        shell_id: str,
        command: str,
        timeout: int = 30
    ) -> dict[str, Any]:
        """Execute a command in an existing shell."""
        pass

    @abstractmethod
    def read_shell_output(
        self,
        sandbox_id: str,
        shell_id: str
    ) -> str:
        """Read currently available shell output."""
        pass

    @abstractmethod
    def close_shell(self, sandbox_id: str, shell_id: str) -> None:
        """Close one shell."""
        pass

    @abstractmethod
    def list_shells(self, sandbox_id: str) -> list[str]:
        """List active shell IDs."""
        pass

    @abstractmethod
    def write_file(self, sandbox_id: str, path: str, content: str) -> None:
        pass

    @abstractmethod
    def read_file(self, sandbox_id: str, path: str) -> str:
        pass

    @abstractmethod
    def terminate(self, sandbox_id: str) -> None:
        """Remove the sandbox and all its resources."""
        pass
