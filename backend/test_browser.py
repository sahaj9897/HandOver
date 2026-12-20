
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

        # 2. Create a simple test webpage.
        html = """
        <!DOCTYPE html>
        <html>
        <head>
            <title>HandOver Browser Test</title>
        </head>
        <body>
            <h1>HandOver Browser Automation</h1>
            <p id="result">Browser is working.</p>
        </body>
        </html>
        """

        sandbox.write_file(
            sandbox_id,
            "index.html",
            html
        )

        # 3. Start HTTP server inside task container.
        result = sandbox.execute_command(
            sandbox_id,
            "python -m http.server 8765 --bind 0.0.0.0 "
            ">/tmp/handover-http.log 2>&1 &"
        )

        assert result["exit_code"] == 0

        # 4. Start separate browser container.
        browser_id = browser.start_browser(sandbox_id)
        print("Browser container:", browser_id)

        # 5. Navigate to the task application.
        navigation = browser.navigate(
            sandbox_id,
            "http://handover-task-browser-test:8765"
        )

        print("Navigation:", navigation)

        assert navigation.get("status", 0) == 200

        # 6. Inspect rendered page.
        page_data = browser.get_page_content(sandbox_id)

        print("Page data:", page_data)

        assert "HandOver Browser Automation" in page_data.get(
            "content", ""
        )

        # 7. Capture screenshot in shared workspace.
        screenshot = browser.screenshot(
            sandbox_id,
            filename="browser-test.png",
            full_page=True
        )

        print("Screenshot:", screenshot)

        # 8. Confirm screenshot exists from task container.
        screenshot_check = sandbox.execute_command(
            sandbox_id,
            "test -f .handover/screenshots/browser-test.png"
        )

        assert screenshot_check["exit_code"] == 0

        # 9. Check browser errors.
        console_errors = browser.get_console_logs(sandbox_id)
        page_errors = browser.get_page_errors(sandbox_id)

        assert not console_errors, console_errors
        assert not page_errors, page_errors

        print("\nBROWSER AUTOMATION TEST PASSED!")

    finally:
        browser.terminate_browser(sandbox_id)
        sandbox.terminate(sandbox_id)

        print("All containers and resources cleaned up.")


if __name__ == "__main__":
    test_browser_automation()
