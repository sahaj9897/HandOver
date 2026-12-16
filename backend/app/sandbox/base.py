
from abc import ABC, abstractmethod
from typing import Any


class SandboxProvider(ABC):
    """common interface for all sandbox providers"""

    @abstractmethod
    def create(self, sandbox_id: str) -> Any:
        """Create a new sandbox."""
        pass

    @abstractmethod
    def execute_command(self, sandbox_id: str, command: str) -> Any:
        """Execute a command inside a sandbox."""
        pass

    @abstractmethod
    def write_file(self, sandbox_id: str, path: str, content: str) -> None:
        """Write content to a file inside a sandbox."""
        pass

    @abstractmethod
    def read_file(self, sandbox_id: str, path: str) -> str:
        """Read content from a file inside a sandbox."""
        pass

    @abstractmethod
    def terminate(self, sandbox_id: str) -> None:
        """Stop and remove a sandbox."""
        pass
