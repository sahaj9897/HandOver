"""Tools for the Tester: it picks checks, and code decides the results."""

import json

from app.agents.loop import Tool
from app.agents.verification import (
    http_call,
    make_check,
    open_page,
    page_problems,
)

TEXT = {"type": "string"}


class CheckRunner:
    """Runs and records checks. Saved checks can be replayed after a fix."""

    def __init__(self, manager, sandbox_id, apps):
        self.manager = manager
        self.sandbox_id = sandbox_id
        self.apps = {
            app["directory"]: app for app in apps if app["status"] == "running"
        }
        self.origin = next(
            (a["url"] for a in self.apps.values() if a["frontend"]), ""
        )
        self.records: dict[str, dict] = {}

    def url(self, app, path):
        if app not in self.apps:
            raise ValueError(
                f"No running app {app!r}. Running: {', '.join(self.apps)}"
            )
        return self.apps[app]["url"] + "/" + str(path or "").lstrip("/")

    # ---------------- exploring, not recorded ----------------

    def http_request(self, app, path, method="GET", body="", **_):
        answer = http_call(
            self.manager, self.sandbox_id, self.url(app, path),
            method, body, self.origin,
        )
        answer["body"] = answer["body"][:1500]
        return json.dumps(answer)

    def view_page(self, app, path="", **_):
        page = open_page(self.manager, self.sandbox_id, self.url(app, path))
        page["text"] = page["text"][:2000]
        return json.dumps(page)

    def read_log(self, app, **_):
        log = self.apps[app]["log_file"]
        return self.manager.execute_command(
            self.sandbox_id, f"tail -c 2500 {log}"
        )["output"]

    # ---------------- recorded checks ----------------

    def record(self, spec):
        name = spec["name"]
        old = self.records.get(name)

        # A wrong result stays. It cannot be replaced by an easier check.
        if old and old["check"]["status"] == "failed":
            raise ValueError(
                f"{name!r} already failed. Use withdraw_check only if the "
                "check itself was wrong."
            )

        run = self._http if spec["type"] == "http" else self._page

        try:
            problems, evidence = run(spec)
            status = "failed" if problems else "passed"
            detail = "\n".join(problems) or evidence
        except Exception as exc:
            # For example a wrong selector: nothing was proven.
            status, detail = "incomplete", str(exc)[-600:]

        check = make_check(
            name, "api" if spec["type"] == "http" else "browser",
            status, detail, written_by="tester",
        )
        self.records[name] = {"spec": spec, "check": check}
        return f"{status.upper()}: {check['detail'][:800]}"

    def _http(self, spec):
        method = spec.get("method") or "GET"
        answer = http_call(
            self.manager, self.sandbox_id, self.url(spec["app"], spec["path"]),
            method, spec.get("body") or "", self.origin,
        )
        problems = []
        if answer["status"] != int(spec["expect_status"]):
            problems.append(
                f"Expected status {spec['expect_status']}, got "
                f"{answer['status']}. Body: {answer['body'][:300]}"
            )
        wanted = spec.get("expect_text")
        if wanted and wanted not in answer["body"]:
            problems.append(
                f"{wanted!r} is not in the answer: {answer['body'][:300]}"
            )
        return problems, (
            f"{method} {spec['path']} gave {answer['status']}: "
            f"{answer['body'][:200]}"
        )

    def _page(self, spec):
        page = open_page(
            self.manager, self.sandbox_id, self.url(spec["app"], spec["path"])
        )
        problems = []
        for step in spec.get("steps") or []:
            action, selector = step["action"], step.get("selector", "")
            if action == "fill":
                self.manager.fill(
                    self.sandbox_id, selector, step.get("value", "")
                )
            elif action == "click":
                self.manager.click(self.sandbox_id, selector)
            else:
                raise ValueError(f"Unknown step {action!r}.")

        text, url = page["text"], ""
        wanted = spec.get("expect_text")
        # The page may need a moment after a click.
        for _ in range(6):
            content = self.manager.get_page_content(self.sandbox_id)
            text, url = content["content"], content["url"]
            if not wanted or wanted in text:
                break
            self.manager.execute_command(self.sandbox_id, "sleep 1")

        if wanted and wanted not in text:
            problems.append(f"{wanted!r} is not on the page. Text: {text[:400]}")
        if spec.get("expect_url") and spec["expect_url"] not in url:
            problems.append(f"Expected {spec['expect_url']!r} in {url}")
        if not wanted and not spec.get("expect_url"):
            raise ValueError("Give expect_text or expect_url.")

        for error in page_problems(self.manager, self.sandbox_id)["page_errors"]:
            problems.append(f"JavaScript error: {error}")

        return problems, f"{url} shows the expected result."

    def withdraw(self, name, reason, **_):
        if name not in self.records:
            return f"There is no check named {name!r}."
        self.records[name]["check"].update(
            status="incomplete",
            detail=f"Withdrawn by the agent: {reason}\n"
            + self.records[name]["check"]["detail"],
        )
        self.records[name]["withdrawn"] = True
        return "Withdrawn. The user will see it as not decided."

    def replay(self, saved):
        """Run the earlier checks again, without any LLM."""
        for record in saved:
            if record.get("withdrawn"):
                self.records[record["spec"]["name"]] = record
            else:
                self.record(record["spec"])

    def tools(self):
        app = {"app": {**TEXT, "enum": list(self.apps)}, "path": TEXT}
        return [
            Tool(
                "http_request", "See how an endpoint answers. Not recorded.",
                {**app, "method": TEXT, "body": TEXT},
                self.http_request, ("app", "path"),
            ),
            Tool(
                "view_page",
                "Open a page in the browser. Returns its text and errors.",
                app, self.view_page, ("app", "path"),
            ),
            Tool(
                "read_log", "Read the end of an app's log.",
                {"app": app["app"]}, self.read_log, ("app",),
            ),
            Tool(
                "check_http", "Record an API check. body is a JSON string.",
                {"name": TEXT, **app, "method": TEXT, "body": TEXT,
                 "expect_status": {"type": "integer"}, "expect_text": TEXT},
                lambda **a: self.record({"type": "http", **a}),
                ("name", "app", "path", "method", "expect_status"),
            ),
            Tool(
                "check_page",
                "Record a browser check: open a page, do the steps, then "
                "look for expect_text or expect_url. Selectors are CSS.",
                {"name": TEXT, **app, "expect_text": TEXT, "expect_url": TEXT,
                 "steps": {"type": "array", "items": {
                     "type": "object",
                     "properties": {
                         "action": {**TEXT, "enum": ["fill", "click"]},
                         "selector": TEXT, "value": TEXT,
                     },
                     "required": ["action", "selector"],
                 }}},
                lambda **a: self.record({"type": "page", **a}),
                ("name", "app", "path"),
            ),
            Tool(
                "withdraw_check", "Take back a check that was itself wrong.",
                {"name": TEXT, "reason": TEXT},
                self.withdraw, ("name", "reason"),
            ),
        ]
