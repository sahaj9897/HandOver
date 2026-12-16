
from app.sandbox.providers.docker_provider import DockerProvider
from app.sandbox.providers.docker_browser_provider import (
    DockerBrowserProvider
)


def test_browser_automation():
    sandbox = DockerProvider()
    browser = DockerBrowserProvider()

    sandbox_id = "browser-test"

    try:
        # 1. Create task container, volume and network.
        container_id = sandbox.create(sandbox_id)
        print("Task container:", container_id)

        # 2. Start a web server inside the task container.
        result = sandbox.execute_command(
            sandbox_id,
            "python -m http.server 8765 --bind 0.0.0.0 "
            ">/tmp/handover-http.log 2>&1 &"
        )

        print("Server startup:", result)

        # 3. Start the separate browser container.
        browser_id = browser.start_browser(sandbox_id)
        print("Browser container:", browser_id)

        # 4. Execute a Playwright workflow.
        script = r'''
from pathlib import Path
from playwright.sync_api import sync_playwright

url = "http://handover-task-browser-test:8765"

with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=True,
        args=["--no-sandbox"]
    )

    page = browser.new_page(
        viewport={"width": 1280, "height": 800}
    )

    response = page.goto(
        url,
        wait_until="domcontentloaded",
        timeout=20000
    )

    if response is None:
        raise RuntimeError("No HTTP response received")

    print("HTTP_STATUS:", response.status)
    print("PAGE_TITLE:", page.title())
    print("PAGE_URL:", page.url)

    screenshot_dir = Path(
        "/workspace/.handover/screenshots"
    )
    screenshot_dir.mkdir(parents=True, exist_ok=True)

    screenshot_path = screenshot_dir / "browser-test.png"

    page.screenshot(
        path=str(screenshot_path),
        full_page=True
    )

    print("SCREENSHOT:", screenshot_path)

    browser.close()
'''

        result = browser.run_script(
            sandbox_id,
            script,
            timeout=60
        )

        print("\nBrowser result:")
        print(result)

        assert result["exit_code"] == 0, (
            "Browser workflow failed:\n" + result["output"]
        )

        assert "HTTP_STATUS: 200" in result["output"]
        assert "SCREENSHOT:" in result["output"]

        # 5. Confirm screenshot exists in shared workspace.
        screenshot_check = sandbox.execute_command(
            sandbox_id,
            "test -f .handover/screenshots/browser-test.png"
        )

        assert screenshot_check["exit_code"] == 0

        print("\nBROWSER AUTOMATION TEST PASSED!")

    finally:
        # Browser must be removed before its task resources.
        browser.terminate_browser(sandbox_id)
        sandbox.terminate(sandbox_id)

        print("All containers and resources cleaned up.")


if __name__ == "__main__":
    test_browser_automation()
