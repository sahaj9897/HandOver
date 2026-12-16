
from typing import Any

from app.sandbox.base import SandboxProvider
from app.sandbox.providers.docker_provider import DockerProvider
from app.sandbox.browser_manager import BrowserManager


class SandboxManager:

    def __init__(
        self,
        provider: SandboxProvider | None = None,
        browser_manager: BrowserManager | None = None
    ):
        self.provider = provider or DockerProvider()
        self.browser_manager = browser_manager or BrowserManager()

    # ---------------- TASK SANDBOX ----------------

    def create_sandbox(self, sandbox_id: str) -> str:
        return self.provider.create(sandbox_id)

    def execute_command(
        self,
        sandbox_id: str,
        command: str
    ) -> dict[str, Any]:
        return self.provider.execute_command(sandbox_id, command)

    def start_shell(self, sandbox_id: str) -> str:
        return self.provider.start_shell(sandbox_id)

    def send_to_shell(
        self,
        sandbox_id: str,
        shell_id: str,
        command: str,
        timeout: int = 30
    ) -> dict[str, Any]:
        return self.provider.send_to_shell(
            sandbox_id,
            shell_id,
            command,
            timeout
        )

    def read_shell_output(
        self,
        sandbox_id: str,
        shell_id: str
    ) -> str:
        return self.provider.read_shell_output(
            sandbox_id,
            shell_id
        )

    def close_shell(
        self,
        sandbox_id: str,
        shell_id: str
    ) -> None:
        self.provider.close_shell(sandbox_id, shell_id)

    def list_shells(self, sandbox_id: str) -> list[str]:
        return self.provider.list_shells(sandbox_id)

    def write_file(
        self,
        sandbox_id: str,
        path: str,
        content: str
    ) -> None:
        self.provider.write_file(sandbox_id, path, content)

    def read_file(self, sandbox_id: str, path: str) -> str:
        return self.provider.read_file(sandbox_id, path)

    # ---------------- BROWSER ----------------

    def start_browser(self, sandbox_id: str) -> str:
        return self.browser_manager.start_browser(sandbox_id)

    def navigate(self, sandbox_id: str, url: str):
        return self.browser_manager.navigate(sandbox_id, url)

    def click(self, sandbox_id: str, selector: str):
        return self.browser_manager.click(sandbox_id, selector)

    def fill(self, sandbox_id: str, selector: str, value: str):
        return self.browser_manager.fill(
            sandbox_id,
            selector,
            value
        )

    def screenshot(
        self,
        sandbox_id: str,
        filename: str = "page.png",
        full_page: bool = True
    ):
        return self.browser_manager.screenshot(
            sandbox_id,
            filename,
            full_page
        )

    def get_page_content(self, sandbox_id: str):
        return self.browser_manager.get_page_content(sandbox_id)

    def get_console_logs(self, sandbox_id: str):
        return self.browser_manager.get_console_logs(sandbox_id)

    def get_page_errors(self, sandbox_id: str):
        return self.browser_manager.get_page_errors(sandbox_id)

    def close_browser(self, sandbox_id: str):
        return self.browser_manager.close_browser(sandbox_id)

    # ---------------- CLEANUP ----------------

    def terminate_sandbox(self, sandbox_id: str) -> None:
        try:
            self.browser_manager.terminate_browser(sandbox_id)
        finally:
            self.provider.terminate(sandbox_id)
