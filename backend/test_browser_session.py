
from app.sandbox.manager import SandboxManager


def test_persistent_browser():
    manager = SandboxManager()
    sandbox_id = "persistent-browser-test"

    html = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>HandOver Browser Test</title>
    </head>
    <body>
        <h1>HandOver Browser</h1>

        <input id="name" placeholder="Enter your name">

        <button id="submit"
                onclick="
                    document.getElementById('result').innerText =
                    'Hello ' + document.getElementById('name').value;
                ">
            Submit
        </button>

        <p id="result">Waiting...</p>
    </body>
    </html>
    """

    try:
        # 1. Create task sandbox.
        manager.create_sandbox(sandbox_id)
        print("Task sandbox created.")

        # 2. Write the test application.
        manager.write_file(
            sandbox_id,
            "index.html",
            html
        )

        # 3. Start the development server.
        result = manager.execute_command(
            sandbox_id,
            "python -m http.server 8765 --bind 0.0.0.0 "
            ">/tmp/server.log 2>&1 &"
        )

        print("Development server started:", result)

        # 4. Start persistent browser.
        manager.start_browser(sandbox_id)
        print("Persistent browser started.")

        # 5. Navigate.
        navigation = manager.navigate(
            sandbox_id,
            "http://handover-task-persistent-browser-test:8765"
        )

        print("Navigation:", navigation)

        assert navigation["status"] == 200

        # 6. Fill the input.
        manager.fill(
            sandbox_id,
            "#name",
            "HandOver"
        )

        print("Input filled.")

        # 7. Click the button.
        manager.click(
            sandbox_id,
            "#submit"
        )

        print("Button clicked.")

        # 8. Inspect the same page.
        content = manager.get_page_content(sandbox_id)

        print("Page content:", content)

        assert "Hello HandOver" in content["content"]

        # 9. Capture screenshot.
        screenshot = manager.screenshot(
            sandbox_id,
            "persistent-test.png"
        )

        print("Screenshot:", screenshot)

        # 10. Check screenshot in shared workspace.
        check = manager.execute_command(
            sandbox_id,
            "test -f .handover/screenshots/persistent-test.png"
        )

        assert check["exit_code"] == 0

        # 11. Check browser errors.
        print("Console errors:", manager.get_console_logs(sandbox_id))
        print("Page errors:", manager.get_page_errors(sandbox_id))

        print("\nPERSISTENT BROWSER TEST PASSED!")

    finally:
        manager.terminate_sandbox(sandbox_id)
        print("Task and browser resources cleaned up.")


if __name__ == "__main__":
    test_persistent_browser()
