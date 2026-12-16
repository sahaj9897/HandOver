
import json
import os
import re

from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

HOST = "0.0.0.0"
PORT = 8765

TOKEN = os.environ["HANDOVER_BROWSER_TOKEN"]

SCREENSHOT_DIR = Path("/workspace/.handover/screenshots")
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

MAX_BODY_SIZE = 1024 * 1024
MAX_TEXT_SIZE = 20000


# --------------------------------------------------
# BROWSER STATE
# --------------------------------------------------

console_logs = deque(maxlen=200)
page_errors = deque(maxlen=100)

# Playwright and all browser operations will run
# in this same main thread.

playwright = sync_playwright().start()

browser = playwright.chromium.launch(
    headless=True,
    args=["--no-sandbox"]
)

context = browser.new_context(
    viewport={
        "width": 1280,
        "height": 800
    }
)

page = context.new_page()


# --------------------------------------------------
# EVENT LISTENERS
# --------------------------------------------------

def record_console(message):

    if message.type == "error":
        console_logs.append(
            message.text[:2000]
        )


def record_page_error(error):

    page_errors.append(
        str(error)[:2000]
    )


def attach_page_listeners(target_page):

    target_page.on(
        "console",
        record_console
    )

    target_page.on(
        "pageerror",
        record_page_error
    )


attach_page_listeners(page)


# --------------------------------------------------
# URL VALIDATION
# --------------------------------------------------

def validate_url(url):

    if not isinstance(url, str) or not url.strip():
        raise ValueError("URL cannot be empty")

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https"):
        raise ValueError(
            "Only HTTP and HTTPS URLs are allowed"
        )

    if not parsed.hostname:
        raise ValueError("Invalid URL")

    return url


# --------------------------------------------------
# PAGE INFORMATION
# --------------------------------------------------

def get_page_content():

    text = page.locator("body").inner_text(
        timeout=10000
    )

    return {
        "url": page.url,
        "title": page.title(),
        "content": text[:MAX_TEXT_SIZE]
    }


# --------------------------------------------------
# BROWSER ACTIONS
# --------------------------------------------------

def perform_action(action, data):

    global context, page

    # HEALTH CHECK
    if action == "health":

        return {
            "status": "ok",
            "browser_connected": browser.is_connected()
        }

    if not browser.is_connected():
        raise RuntimeError(
            "Chromium is disconnected"
        )

    # NAVIGATE
    if action == "navigate":

        url = validate_url(data.get("url"))

        wait_until = data.get(
            "wait_until",
            "domcontentloaded"
        )

        if wait_until not in (
            "load",
            "domcontentloaded",
            "networkidle",
            "commit"
        ):
            raise ValueError(
                "Invalid wait_until value"
            )

        response = page.goto(
            url,
            wait_until=wait_until,
            timeout=30000
        )

        return {
            "url": page.url,
            "title": page.title(),
            "status": (
                response.status
                if response else None
            )
        }

    # CLICK
    if action == "click":

        selector = data.get("selector")

        if not selector:
            raise ValueError("Selector is required")

        page.locator(selector).click(
            timeout=10000
        )

        return {
            "success": True,
            "message": "Element clicked"
        }

    # FILL
    if action == "fill":

        selector = data.get("selector")
        value = data.get("value")

        if not selector:
            raise ValueError("Selector is required")

        if value is None:
            raise ValueError("Value is required")

        page.locator(selector).fill(
            str(value),
            timeout=10000
        )

        return {
            "success": True,
            "message": "Input filled"
        }

    # SCREENSHOT
    if action == "screenshot":

        filename = data.get(
            "filename",
            "page.png"
        )

        if not isinstance(filename, str):
            raise ValueError("Invalid filename")

        if not re.fullmatch(
            r"[a-zA-Z0-9_.-]{1,100}\.png",
            filename
        ):
            raise ValueError(
                "Invalid screenshot filename"
            )

        screenshot_path = SCREENSHOT_DIR / filename

        page.screenshot(
            path=str(screenshot_path),
            full_page=bool(
                data.get("full_page", True)
            )
        )

        return {
            "path": str(screenshot_path),
            "filename": filename
        }

    # PAGE CONTENT
    if action == "content":

        return get_page_content()

    # CONSOLE LOGS
    if action == "console_logs":

        return {
            "logs": list(console_logs)
        }

    # PAGE ERRORS
    if action == "page_errors":

        return {
            "errors": list(page_errors)
        }

    # RESET PAGE
    if action == "close_browser":

        context.close()

        context = browser.new_context(
            viewport={
                "width": 1280,
                "height": 800
            }
        )

        page = context.new_page()

        attach_page_listeners(page)

        console_logs.clear()
        page_errors.clear()

        return {
            "success": True,
            "message": "Browser page reset"
        }

    raise ValueError(
        f"Unknown browser action: {action}"
    )


# --------------------------------------------------
# HTTP HANDLER
# --------------------------------------------------

class BrowserHandler(BaseHTTPRequestHandler):

    def send_json(self, status, payload):

        body = json.dumps(payload).encode("utf-8")

        self.send_response(status)

        self.send_header(
            "Content-Type",
            "application/json"
        )

        self.send_header(
            "Content-Length",
            str(len(body))
        )

        self.end_headers()

        self.wfile.write(body)

    # HEALTH ENDPOINT
    def do_GET(self):

        if self.path != "/health":

            self.send_json(
                404,
                {"error": "Not found"}
            )

            return

        try:

            result = perform_action(
                "health",
                {}
            )

            self.send_json(200, result)

        except Exception as exc:

            self.send_json(
                500,
                {"error": str(exc)[:2000]}
            )

    # ACTION ENDPOINT
    def do_POST(self):

        authorization = self.headers.get(
            "Authorization"
        )

        if authorization != f"Bearer {TOKEN}":

            self.send_json(
                401,
                {"error": "Unauthorized"}
            )

            return

        if not self.path.startswith("/action/"):

            self.send_json(
                404,
                {"error": "Not found"}
            )

            return

        try:

            length = int(
                self.headers.get(
                    "Content-Length",
                    "0"
                )
            )

            if length <= 0 or length > MAX_BODY_SIZE:

                raise ValueError(
                    "Invalid request body size"
                )

            raw_body = self.rfile.read(length)

            data = json.loads(
                raw_body.decode("utf-8")
            )

            if not isinstance(data, dict):

                raise ValueError(
                    "Request body must be a JSON object"
                )

            action = self.path.removeprefix(
                "/action/"
            )

            result = perform_action(
                action,
                data
            )

            self.send_json(
                200,
                {"result": result}
            )

        except Exception as exc:

            self.send_json(
                400,
                {"error": str(exc)[:2000]}
            )

    def log_message(self, format, *args):
        return


# --------------------------------------------------
# START SERVER
# --------------------------------------------------

server = HTTPServer(
    (HOST, PORT),
    BrowserHandler
)

print(
    "HandOver Browser Service started on port 8765",
    flush=True
)

try:

    server.serve_forever()

finally:

    server.server_close()

    context.close()

    browser.close()

    playwright.stop()
