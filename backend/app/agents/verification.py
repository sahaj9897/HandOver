"""
Verification. Everything here is plain Python: commands run, and exit codes
and HTTP answers decide. No LLM can declare that something passed.

A check is a dict with name, kind, status, detail and evidence. Statuses:
  passed       it ran and was correct
  failed       it ran and was wrong
  preexisting  it was already wrong before HandOver's change
  incomplete   it was needed but could not be decided
  skipped      there was nothing to run
"""

import json
import re
import shlex
from pathlib import PurePosixPath

from app.sandbox.application_runner import ApplicationRunner
from app.sandbox.git_workspace import GitWorkspace
from app.sandbox.project_detector import detect_project
from app.sandbox.project_setup import install_dependencies
from app.sandbox.verifier import check_syntax, run_tests

MANIFESTS = {"package.json", "requirements.txt", "pyproject.toml"}
EVIDENCE = {"tests", "browser", "api"}


def clean(text, limit=3000):
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(text or "")).replace("\x00", "")
    return text if len(text) <= limit else "[...]\n" + text[-limit:]


def make_check(name, kind, status, detail="", **evidence):
    return {
        "name": name, "kind": kind, "status": status,
        "detail": clean(detail), **evidence,
    }


def list_repo_files(manager, sandbox_id):
    raw = GitWorkspace(manager, sandbox_id).git(
        "ls-files -co --exclude-standard -z"
    )
    return [path for path in raw.split("\0") if path]


# ------------------------------------------------------------------
# Install and repository tests
# ------------------------------------------------------------------

def install(manager, sandbox_id):
    files = list_repo_files(manager, sandbox_id)
    project = detect_project(files)
    result = install_dependencies(manager, sandbox_id, project)
    checks = []

    for app in result["applications"]:
        if app["status"] == "skipped":
            continue
        checks.append(make_check(
            f"Install packages in {app['directory']}", "install",
            "passed" if app["status"] == "completed" else "failed",
            "" if app["status"] == "completed" else app["output"],
            command=app["command"], exit_code=app["exit_code"],
        ))

    return project, checks


def test_checks(manager, sandbox_id, project, baseline):
    files = list_repo_files(manager, sandbox_id)
    results = run_tests(manager, sandbox_id, project["applications"], files)
    checks = []

    for directory, result in results.items():
        before = (baseline or {}).get(directory)
        if result["exit_code"] == 0:
            status = "passed"
        elif before and before["exit_code"] != 0:
            status = "preexisting"
        else:
            status = "failed"
        checks.append(make_check(
            f"Repository tests in {directory}", "tests", status,
            result["output"], exit_code=result["exit_code"],
        ))

    for directory in baseline or {}:
        if directory not in results:
            checks.append(make_check(
                f"Repository tests in {directory}", "tests", "failed",
                "These tests existed before the change and are now gone.",
            ))

    if not checks:
        checks.append(make_check(
            "Repository tests", "tests", "skipped",
            "The repository has no automated tests.",
        ))

    return checks, results


# ------------------------------------------------------------------
# Running applications
# ------------------------------------------------------------------

FRONTEND = ('"vite"', '"next"', '"react-scripts"', '"@angular/core"')


def mark_frontends(manager, sandbox_id, applications):
    for app in applications:
        app["frontend"] = False
        if app["type"] == "node":
            package = manager.read_file(
                sandbox_id,
                str(PurePosixPath(app["directory"]) / "package.json"),
            )
            app["frontend"] = any(name in package for name in FRONTEND)


def backend_ports(manager, sandbox_id, applications):
    """Find the backend port that the frontend's code calls."""
    frontends = [a for a in applications if a.get("frontend")]
    backends = [a for a in applications if not a.get("frontend")]

    if len(frontends) != 1 or len(backends) != 1:
        return {}

    folder = shlex.quote(frontends[0]["directory"])
    output = manager.execute_command(
        sandbox_id,
        "git grep -h -o -E '(localhost|127\\.0\\.0\\.1):[0-9]{4,5}' "
        f"-- {folder} ':(exclude)*.md' ':(exclude)*lock*' "
        "| sed 's/.*://' | sort | uniq -c | sort -rn",
    )["output"]

    for line in output.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] not in {"3000", "5173"}:
            return {backends[0]["directory"]: int(parts[1])}

    return {}


def start_apps(manager, sandbox_id, project):
    runner = ApplicationRunner(manager)
    runner.stop_all(sandbox_id)
    applications = project["applications"]
    mark_frontends(manager, sandbox_id, applications)
    # Backends first, so a frontend finds its API at once.
    ordered = sorted(applications, key=lambda app: app["frontend"])
    result = runner.start_multiple(
        sandbox_id, ordered,
        ports=backend_ports(manager, sandbox_id, applications),
    )
    frontends = {a["directory"] for a in applications if a["frontend"]}
    for app in result["applications"]:
        app["frontend"] = app["directory"] in frontends
    return result["applications"]


HTTP_SCRIPT = """
import json, sys, urllib.request, urllib.error
spec = json.loads(sys.argv[1])
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args): return None
body = spec.get("body")
request = urllib.request.Request(
    spec["url"], method=spec["method"],
    data=body.encode() if body else None,
    headers=spec["headers"],
)
try:
    answer = urllib.request.build_opener(NoRedirect).open(request, timeout=20)
except urllib.error.HTTPError as exc:
    answer = exc
keep = ("content-type", "location", "set-cookie", "access-control-allow-origin",
        "access-control-allow-credentials")
print(json.dumps({
    "status": answer.status if hasattr(answer, "status") else answer.code,
    "headers": {k.lower(): v for k, v in answer.headers.items() if k.lower() in keep},
    "body": answer.read(200000).decode("utf-8", "replace"),
}))
"""


def http_call(manager, sandbox_id, url, method="GET", body="", origin=""):
    headers = {}
    if body:
        headers["Content-Type"] = "application/json"
    if origin:
        headers["Origin"] = origin
    spec = json.dumps({
        "url": url, "method": method.upper(), "body": body, "headers": headers,
    })
    result = manager.execute_command(
        sandbox_id,
        f"python -c {shlex.quote(HTTP_SCRIPT)} {shlex.quote(spec)}",
    )
    if result["exit_code"] != 0:
        last = result["output"].strip().splitlines()[-1:]
        raise RuntimeError(f"No HTTP answer from {url}: {' '.join(last)}")
    return json.loads(result["output"])


# Console messages that do not mean the app is broken.
HARMLESS = re.compile(
    "^The Cross-Origin-Opener-Policy header"   # the sandbox uses http
    "|net::ERR_NAME_NOT_RESOLVED"              # an outside site, no internet
    "|the server responded with a status of 40[13]"  # not logged in
)


def open_page(manager, sandbox_id, url):
    """Open a fresh page. Returns its text and the errors it produced."""
    manager.start_browser(sandbox_id)
    manager.close_browser(sandbox_id)
    page = manager.navigate(sandbox_id, url)
    manager.execute_command(sandbox_id, "sleep 1.5")
    content = manager.get_page_content(sandbox_id)
    return {
        "status": page.get("status"),
        "title": content.get("title", ""),
        "text": content.get("content", ""),
        **page_problems(manager, sandbox_id),
    }


def page_problems(manager, sandbox_id):
    return {
        "page_errors": manager.get_page_errors(sandbox_id),
        "console_errors": [
            line for line in manager.get_console_logs(sandbox_id)
            if not HARMLESS.search(line)
        ],
    }


def is_web_page(manager, sandbox_id, url):
    try:
        answer = http_call(manager, sandbox_id, url)
    except RuntimeError:
        return False
    return "html" in answer["headers"].get("content-type", "")


def app_checks(manager, sandbox_id, apps, screenshot=False):
    """One check per started app, and one per home page."""
    checks, image = [], None

    for app in apps:
        where = app["directory"]

        if app["status"] == "skipped":
            continue

        if app["status"] == "failed":
            checks.append(make_check(
                f"Start app in {where}", "app", "failed", app["error"],
            ))
            continue

        checks.append(make_check(
            f"Start app in {where}", "app", "passed", app["url"],
        ))

        if not is_web_page(manager, sandbox_id, app["url"]):
            continue

        name = f"Home page of {where}"

        try:
            page = open_page(manager, sandbox_id, app["url"])
        except Exception as exc:
            checks.append(make_check(name, "browser", "incomplete", str(exc)))
            continue

        problems = page["page_errors"] + page["console_errors"]
        bad_status = (page["status"] or 200) >= 400
        checks.append(make_check(
            name, "browser",
            "failed" if problems or bad_status else "passed",
            "\n".join(problems) or f"Status {page['status']}: {page['title']}",
            problems=problems,
        ))

        if screenshot and image is None:
            image = take_screenshot(manager, sandbox_id)

    return checks, image


def take_screenshot(manager, sandbox_id):
    try:
        manager.screenshot(sandbox_id, "page.png", False)
        data = GitWorkspace(manager, sandbox_id).read_base64(
            ".handover/screenshots/page.png"
        )
        return data if len(data) < 1_500_000 else None
    except Exception:
        return None


def compare_with_baseline(checks, before):
    """A problem that was there before the change is not the Coder's."""
    old = {check["name"]: check for check in before}

    for check in checks:
        earlier = old.get(check["name"])
        if check["status"] != "failed" or not earlier:
            continue
        if earlier["status"] != "failed":
            continue
        new = [
            problem for problem in check.get("problems", [])
            if problem not in earlier.get("problems", [])
        ]
        if not new:
            check["status"] = "preexisting"
        else:
            check["detail"] = clean("New problems:\n" + "\n".join(new))


# ------------------------------------------------------------------
# The judge
# ------------------------------------------------------------------

TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/|[._-])(test|spec)[._-]|(^|/)test\.\w+$")


def task_is_proven(checks, changed, baseline):
    """
    Old tests that still pass show that nothing broke. They do not show that
    the task was done. That needs a check or a test made for this task.
    """
    if any(
        c.get("written_by") == "tester" and c["status"] == "passed"
        for c in checks
    ):
        return True

    tests_pass = any(
        c["kind"] == "tests" and c["status"] == "passed" for c in checks
    )
    were_failing = any(r["exit_code"] != 0 for r in (baseline or {}).values())
    return tests_pass and (
        were_failing or any(TEST_FILE.search(path) for path in changed)
    )


def judge(checks, review=None, proven=True):
    """Decide from evidence only: verified, failed or incomplete."""
    failed = [c["name"] for c in checks if c["status"] == "failed"]
    if failed:
        return "failed", "Failed: " + "; ".join(failed)

    reasons = [
        f"{c['name']} ({'already failing before' if c['status'] == 'preexisting' else 'not decided'})"
        for c in checks if c["status"] in ("incomplete", "preexisting")
    ]

    if review is not None and review.get("status") != "approved":
        reasons.append("the reviewer did not approve the change")

    if not any(
        c["status"] == "passed" and c["kind"] in EVIDENCE for c in checks
    ):
        reasons.append("no test, API check or page check could run")
    elif not proven:
        reasons.append(
            "nothing broke, but no check covers the task itself"
        )

    if reasons:
        return "incomplete", "Not fully verified: " + "; ".join(reasons)

    count = sum(c["status"] == "passed" for c in checks)
    return "verified", f"All {count} checks passed."
