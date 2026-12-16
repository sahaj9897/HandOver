
from typing import Any

from app.sandbox.providers.docker_browser_provider import (
    DockerBrowserProvider
)


class BrowserManager:
    """High-level interface for persistent browser automation."""

    def __init__(
        self,
        provider: DockerBrowserProvider | None = None
    ):
        self.provider = provider or DockerBrowserProvider()

    def start_browser(self, sandbox_id: str) -> str:
        return self.provider.start_browser(sandbox_id)

    def navigate(
        self,
        sandbox_id: str,
        url: str
    ) -> dict[str, Any]:
        return self.provider.navigate(sandbox_id, url)

    def click(
        self,
        sandbox_id: str,
        selector: str
    ) -> dict[str, Any]:
        return self.provider.click(sandbox_id, selector)

    def fill(
        self,
        sandbox_id: str,
        selector: str,
        value: str
    ) -> dict[str, Any]:
        return self.provider.fill(
            sandbox_id,
            selector,
            value
        )

    def screenshot(
        self,
        sandbox_id: str,
        filename: str = "page.png",
        full_page: bool = True
    ) -> dict[str, Any]:
        return self.provider.screenshot(
            sandbox_id,
            filename,
            full_page
        )

    def get_page_content(
        self,
        sandbox_id: str
    ) -> dict[str, Any]:
        return self.provider.get_page_content(sandbox_id)

    def get_console_logs(
        self,
        sandbox_id: str
    ) -> list[str]:
        return self.provider.get_console_logs(sandbox_id)

    def get_page_errors(
        self,
        sandbox_id: str
    ) -> list[str]:
        return self.provider.get_page_errors(sandbox_id)

    def close_browser(self, sandbox_id: str) -> None:
        self.provider.close_browser(sandbox_id)

    def terminate_browser(self, sandbox_id: str) -> None:
        self.provider.terminate_browser(sandbox_id)
