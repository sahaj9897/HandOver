
import os
import json
import uuid
import random
import time

from pathlib import PurePosixPath
from app.sandbox.patch_executor import apply_changes_to_workspace
from langchain.chat_models import init_chat_model
from app.sandbox.verifier import check_syntax, run_tests

from app.core.config import settings
from app.agents.state import AgentState

from app.agents.prompts import (
    PLANNER_PROMPT,
    CODER_PROMPT,
    REVIEWER_PROMPT,
    TESTER_PROMPT,
    DEBUGGER_PROMPT,
)

from app.sandbox.manager import SandboxManager
from app.sandbox.repository_cloner import RepositoryCloner
from app.sandbox.project_detector import detect_project
from app.sandbox.project_setup import install_dependencies
from app.sandbox.application_runner import ApplicationRunner


# --------------------------------------------------
# SHARED SANDBOX MANAGER
# --------------------------------------------------

_sandbox_manager = None


def get_sandbox_manager():

    global _sandbox_manager

    if _sandbox_manager is None:
        _sandbox_manager = SandboxManager()

    return _sandbox_manager


# --------------------------------------------------
# LLM FACTORY
# --------------------------------------------------

def get_llm():

    provider = settings.LLM_PROVIDER.lower()

    api_keys = {
        "groq": settings.GROQ_API_KEY,
        "openai": settings.OPENAI_API_KEY,
        "google_genai": settings.GOOGLE_API_KEY,
        "anthropic": settings.ANTHROPIC_API_KEY,
    }

    env_names = {
        "groq": "GROQ_API_KEY",
        "openai": "OPENAI_API_KEY",
        "google_genai": "GOOGLE_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
    }

    api_key = api_keys.get(provider)
    env_name = env_names.get(provider)

    if not api_key or not env_name:
        raise ValueError(
            f"API key for provider '{provider}' is missing "
            "or the provider is unsupported."
        )

    os.environ[env_name] = api_key

    return init_chat_model(
        model=settings.LLM_MODEL,
        model_provider=provider,
        temperature=settings.LLM_TEMPERATURE,
    )


def invoke_llm_with_retry(llm, messages, max_retries=3):
    """Invoke the model with bounded retries for temporary rate limits.

    Non-rate-limit errors are raised immediately. A short exponential backoff
    helps with transient 429 responses without hiding persistent quota issues.
    """
    for attempt in range(max_retries + 1):
        try:
            return llm.invoke(messages)
        except Exception as exc:
            status_code = getattr(exc, "status_code", None)
            response = getattr(exc, "response", None)
            if status_code is None and response is not None:
                status_code = getattr(response, "status_code", None)

            message = str(exc).lower()
            is_rate_limit = (
                status_code == 429
                or "rate limit" in message
                or "rate_limit_exceeded" in message
            )

            if not is_rate_limit or attempt >= max_retries:
                raise

            # Respect Retry-After when the provider supplies it.
            retry_after = None
            headers = getattr(response, "headers", None)
            if headers:
                retry_after = headers.get("retry-after")

            try:
                delay = float(retry_after) if retry_after else min(2 ** attempt, 8)
            except (TypeError, ValueError):
                delay = min(2 ** attempt, 8)

            delay = max(1.0, min(delay, 30.0)) + random.uniform(0, 0.25)
            print(
                f"LLM rate limit reached. Retrying in {delay:.1f}s "
                f"(attempt {attempt + 1}/{max_retries})."
            )
            time.sleep(delay)


def response_text(response):

    content = response.content

    if isinstance(content, str):
        return content

    return str(content)


# --------------------------------------------------
# REPOSITORY FILE SCANNER
# --------------------------------------------------

def scan_repository(manager, sandbox_id: str):
    """
    Scan the complete repository while excluding generated,
    dependency, and version-control directories.
    """

    command = (
        "find . "
        "\\( "
        "-type d "
        "\\( "
        "-name .git "
        "-o -name node_modules "
        "-o -name .venv "
        "-o -name venv "
        "-o -name __pycache__ "
        "-o -name dist "
        "-o -name build "
        "-o -name .next "
        "-o -name coverage "
        "-o -name .pytest_cache "
        "-o -name target "
        "-o -name vendor "
        "\\) "
        "-prune "
        "\\) "
        "-o -type f -print "
        "| sort"
    )

    result = manager.execute_command(
        sandbox_id,
        command,
    )

    if result.get("exit_code") != 0:
        raise RuntimeError(
            "Repository scanning failed:\n"
            + result.get("output", "")
        )

    files = [
        path.strip().removeprefix("./")
        for path in result.get("output", "").splitlines()
        if path.strip()
    ]

    return files


# --------------------------------------------------
# REPOSITORY CONTEXT BUILDER
# --------------------------------------------------

def build_repository_context(manager, sandbox_id):

    files = scan_repository(manager, sandbox_id)

    important_names = {
        "package.json",
        "pyproject.toml",
        "requirements.txt",
        "Pipfile",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "go.mod",
        "Cargo.toml",
        "composer.json",
        "Gemfile",
        "Dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "README",
        "README.md",
        "README.txt",
        "README.rst",
        "AGENTS.md",
        "vite.config.js",
        "vite.config.ts",
        "next.config.js",
        "next.config.ts",
        "tsconfig.json",
        "manage.py",
    }

    source_extensions = {
        ".py",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".java",
        ".go",
        ".rs",
        ".cpp",
        ".c",
        ".h",
        ".hpp",
        ".cs",
        ".php",
        ".rb",
        ".swift",
        ".kt",
        ".sql",
    }

    # Never include secret files or dependency lockfiles
    # in the LLM context.
    excluded_names = {
        ".env",
        ".env.local",
        ".env.production",
        ".env.development",
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "Pipfile.lock",
        "Cargo.lock",
        "composer.lock",
        "Gemfile.lock",
        "id_rsa",
        "id_ed25519",
    }

    def safe_to_read(path):
        name = PurePosixPath(path).name.lower()

        if name in excluded_names:
            return False

        if name.startswith(".env."):
            return False

        if name.endswith((".pem", ".key", ".p12", ".pfx")):
            return False

        return True

    selected_files = []
    selected_set = set()

    def add_file(path):
        if path in selected_set:
            return

        if not safe_to_read(path):
            return

        selected_files.append(path)
        selected_set.add(path)

    # 1. Include important manifests and configuration files.
    for path in files:
        if PurePosixPath(path).name in important_names:
            add_file(path)

    # 2. Include likely application entry points.
    entry_names = {
        "index.js",
        "index.jsx",
        "index.ts",
        "index.tsx",
        "server.js",
        "server.ts",
        "main.py",
        "app.py",
        "main.go",
        "main.rs",
        "Program.cs",
        "App.js",
        "App.jsx",
        "App.tsx",
    }

    for path in files:
        if PurePosixPath(path).name in entry_names:
            add_file(path)

    # 3. Include representative source files from each
    # top-level application directory.
    source_groups = {}

    for path in files:
        parsed = PurePosixPath(path)

        if parsed.suffix.lower() not in source_extensions:
            continue

        if path in selected_set or not safe_to_read(path):
            continue

        group = (
            parsed.parts[0]
            if len(parsed.parts) > 1
            else "."
        )

        source_groups.setdefault(group, []).append(path)

    # Select files round-robin so one large folder
    # cannot consume the entire source-file allowance.
    group_lists = list(source_groups.values())

    source_limit = 24
    source_count = 0
    index = 0

    while source_count < source_limit:

        added_in_round = False

        for group in group_lists:
            if index < len(group):
                add_file(group[index])
                source_count += 1
                added_in_round = True

                if source_count >= source_limit:
                    break

        if not added_in_round:
            break

        index += 1

    # 4. Build a useful repository tree.
    tree_limit = 500

    tree = files[:tree_limit]

    tree_text = "\n".join(tree)

    if len(files) > tree_limit:
        tree_text += (
            f"\n... {len(files) - tree_limit} "
            "additional files omitted from display."
        )

    context_parts = [
        "REPOSITORY FILE TREE:",
        tree_text,
        "\nREPOSITORY FILE COUNT:",
        str(len(files)),
        "\nSELECTED FILE CONTENTS:",
    ]

    total_chars = 0
    max_total_chars = 24000
    max_file_chars = 3500

    # 5. Read selected files using a larger context budget.
    for path in selected_files:

        if total_chars >= max_total_chars:
            break

        try:
            content = manager.read_file(
                sandbox_id,
                path,
            )

            if not isinstance(content, str):
                content = str(content)

            remaining = max_total_chars - total_chars

            content = content[:min(
                max_file_chars,
                remaining,
            )]

            section = (
                f"\n--- FILE: {path} ---\n"
                f"{content}\n"
            )

            context_parts.append(section)
            total_chars += len(section)

        except Exception as exc:
            context_parts.append(
                f"\n--- FILE: {path} ---\n"
                f"Could not read file: {exc}\n"
            )

    return "\n".join(context_parts)


# --------------------------------------------------
# PREPARE WORKSPACE
# --------------------------------------------------

def prepare_workspace_node(state: AgentState):

    manager = get_sandbox_manager()

    sandbox_id = (
        state.get("sandbox_id")
        or f"run-{uuid.uuid4().hex[:16]}"
    )

    try:

        # Create Docker sandbox.
        if not state.get("sandbox_id"):

            manager.create_sandbox(sandbox_id)

        repository_url = state.get("repository_url")

        if repository_url:

            cloner = RepositoryCloner()

            clone_result = cloner.clone(
                manager=manager,
                sandbox_id=sandbox_id,
                repository_url=repository_url,
                branch=state.get("repository_branch"),
            )

            repository_status = clone_result["status"]

        else:

            repository_status = "not_provided"

        return {
            "sandbox_id": sandbox_id,
            "repository_status": repository_status,
            "workspace_status": "ready",
            "retry_count": state.get("retry_count", 0),
            "max_retries": state.get("max_retries", 2),
        }

    except Exception as exc:

        return {
            "sandbox_id": sandbox_id,
            "workspace_status": "failed",
            "repository_status": "failed",
            "execution_status": "failed",
            "execution_exit_code": 1,
            "execution_output": str(exc),
            "errors": [str(exc)],
        }


# --------------------------------------------------
# PLANNER AGENT
# --------------------------------------------------

def planner_node(state: AgentState):

    manager = get_sandbox_manager()

    sandbox_id = state.get("sandbox_id")

    if not sandbox_id:
        raise RuntimeError(
            "Planner cannot run without a prepared workspace."
        )

    repository_context = build_repository_context(
        manager,
        sandbox_id,
    )

    llm = get_llm()

    response = invoke_llm_with_retry(llm, [
        ("system", PLANNER_PROMPT),
        (
            "human",
            f"""
USER TASK:
{state["task"][:1000]}

ACTUAL REPOSITORY CONTEXT:
{repository_context[:3500]}

Analyze the repository and create a concise implementation plan.
Do not generate code.
"""
        ),
    ])

    return {
        "repository_context": repository_context,
        "plan": response_text(response),
    }


# --------------------------------------------------
# CODER AGENT
# --------------------------------------------------

# --------------------------------------------------
# CODER AGENT
# --------------------------------------------------

def coder_node(state: AgentState):

    manager = get_sandbox_manager()
    sandbox_id = state.get("sandbox_id")

    if not sandbox_id:
        raise RuntimeError(
            "Coder cannot run without a prepared sandbox."
        )

    # IMPORTANT:
    # Refresh repository context on every attempt.
    # This ensures retries use the latest workspace files,
    # including changes made during the previous attempt.

    current_repository_context = build_repository_context(
        manager,
        sandbox_id,
    )

    llm = get_llm()

    response = invoke_llm_with_retry(llm, [
        ("system", CODER_PROMPT),
        (
            "human",
            f"""
ORIGINAL TASK:
{state["task"][:1000]}

CURRENT REPOSITORY CONTEXT:
{current_repository_context[:5000]}

IMPLEMENTATION PLAN:
{state.get("plan", "")[:2000]}

PREVIOUS IMPLEMENTATION:
{state.get("code_changes", "")[:3500]}

REVIEW AND DEBUG FEEDBACK:
{state.get("review_feedback", "")[:2000]}

PREVIOUS EXECUTION RESULTS:
{state.get("test_results", "")[:2000]}

Generate the required file operations.

For existing files, use exact old_text/new_text patches.
For new files, use create operations.

Return only valid JSON.
"""
        ),
    ])

    return {
        "repository_context": current_repository_context,
        "code_changes": response_text(response),
        "review_feedback": "",
        "is_approved": False,
    }


# --------------------------------------------------
# REVIEWER AGENT
# --------------------------------------------------

def reviewer_node(state: AgentState):

    llm = get_llm()

    response = invoke_llm_with_retry(llm, [
        ("system", REVIEWER_PROMPT),
        (
            "human",
            f"""
TASK:
{state["task"][:1000]}

PLAN:
{state.get("plan", "")[:1500]}

REPOSITORY CONTEXT:
{state.get("repository_context", "")[:1500]}

GENERATED IMPLEMENTATION:
{state.get("code_changes", "")[:3500]}

Review the implementation.
"""
        ),
    ])

    feedback = response_text(response)

    approved = (
        "VERDICT: APPROVED" in feedback.upper()
        and "VERDICT: REJECTED" not in feedback.upper()
    )

    return {
        "review_feedback": feedback,
        "is_approved": approved,
    }


# --------------------------------------------------
# PARSE CODER JSON
# --------------------------------------------------

def parse_code_changes(raw_code: str):
    """
    Parse structured file operations returned by the Coder.

    Detailed path and patch validation is handled by patch_applier.py.
    """

    if not isinstance(raw_code, str):
        raise ValueError("Coder output must be a string.")

    raw_code = raw_code.strip()

    # Remove optional Markdown JSON fences.
    if raw_code.startswith("```"):

        lines = raw_code.splitlines()

        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]

        lines = lines[1:]
        raw_code = "\n".join(lines)

    start = raw_code.find("{")
    end = raw_code.rfind("}")

    if start == -1 or end == -1 or end < start:
        raise ValueError(
            "Coder did not return valid JSON."
        )

    try:
        data = json.loads(raw_code[start:end + 1])

    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Coder returned malformed JSON: {exc}"
        ) from exc

    if not isinstance(data, dict):
        raise ValueError(
            "Coder output must be a JSON object."
        )

    files = data.get("files")

    if not isinstance(files, list) or not files:
        raise ValueError(
            'Coder returned no files in the "files" list.'
        )

    if len(files) > 30:
        raise ValueError(
            "Too many files in one implementation."
        )

    for file in files:

        if not isinstance(file, dict):
            raise ValueError(
                "Each file operation must be an object."
            )

        if not isinstance(file.get("path"), str):
            raise ValueError(
                "Each file operation needs a string path."
            )

        operation = file.get("operation")

        if operation not in {"create", "patch"}:
            raise ValueError(
                f"Unsupported file operation: {operation!r}"
            )

    return data

# --------------------------------------------------
# BROWSER CHECK
# --------------------------------------------------

def run_browser_check(manager, sandbox_id, browser_url):

    if not browser_url:
        return {
            "browser_status": "skipped",
            "browser_url": "",
            "browser_title": "",
            "browser_content": "",
            "browser_screenshot": "",
            "browser_console_errors": [],
            "browser_page_errors": [],
        }

    manager.start_browser(sandbox_id)
    # Fresh page: clears errors recorded during the previous attempt.
    manager.close_browser(sandbox_id)

    navigation = manager.navigate(
        sandbox_id,
        browser_url,
    )

    status = navigation.get("status")

    if status is not None and status >= 400:
        raise RuntimeError(
            f"Application returned HTTP status {status}"
        )

    page_data = manager.get_page_content(sandbox_id)

    screenshot_data = manager.screenshot(
        sandbox_id,
        "agent-run.png",
    )

    # This message only says that the sandbox uses http, not https.
    console_errors = [
        error
        for error in manager.get_console_logs(sandbox_id)
        if not error.startswith("The Cross-Origin-Opener-Policy header")
    ]
    page_errors = manager.get_page_errors(sandbox_id)

    return {
        "browser_status": "completed",
        "browser_url": navigation.get(
            "url",
            browser_url,
        ),
        "browser_title": page_data.get("title", ""),
        "browser_content": page_data.get("content", ""),
        "browser_screenshot": screenshot_data.get("path", ""),
        "browser_console_errors": console_errors or [],
        "browser_page_errors": page_errors or [],
    }

 
# --------------------------------------------------
# DOCKER EXECUTOR NODE
# --------------------------------------------------

def executor_node(state: AgentState):

    manager = get_sandbox_manager()
    sandbox_id = state.get("sandbox_id")

    setup_result = {
        "status": "not_started",
        "applications": [],
    }

    application_results = []
    baseline_tests = state.get("baseline_tests")

    try:

        if not sandbox_id:
            raise RuntimeError(
                "Executor received no prepared sandbox."
            )

        if state.get("workspace_status") != "ready":
            raise RuntimeError(
                "Workspace is not ready."
            )

        # --------------------------------------------------
        # 1. PARSE STRUCTURED FILE OPERATIONS
        # --------------------------------------------------

        patch_document = parse_code_changes(
            state["code_changes"]
        )

        # --------------------------------------------------
        # 2. BASELINE TESTS
        # --------------------------------------------------

        # Run before the first modification only.
        # This helps distinguish pre-existing failures
        # from failures introduced by our implementation.

        if baseline_tests is None:

            original_files = scan_repository(
                manager,
                sandbox_id,
            )

            original_project = detect_project(
                original_files
            )

            install_dependencies(
                manager,
                sandbox_id,
                original_project,
            )

            baseline_tests = run_tests(
                manager,
                sandbox_id,
                original_project["applications"],
                original_files,
            )

        # --------------------------------------------------
        # 3. APPLY DETERMINISTIC PATCHES
        # --------------------------------------------------

        applied_changes = apply_changes_to_workspace(
            manager=manager,
            sandbox_id=sandbox_id,
            document=patch_document,
        )

        changed_files = [
            item["path"]
            for item in applied_changes
        ]

        # --------------------------------------------------
        # 4. SYNTAX VERIFICATION
        # --------------------------------------------------

        syntax_errors = check_syntax(
            manager,
            sandbox_id,
            changed_files,
        )

        if syntax_errors:
            raise RuntimeError(
                "Syntax verification failed:\n"
                + syntax_errors
            )

        # --------------------------------------------------
        # 5. DETECT PROJECT
        # --------------------------------------------------

        project_files = scan_repository(
            manager,
            sandbox_id,
        )

        project_info = detect_project(
            project_files
        )

        # --------------------------------------------------
        # 6. INSTALL DEPENDENCIES
        # --------------------------------------------------

        setup_result = install_dependencies(
            manager,
            sandbox_id,
            project_info,
        )

        if setup_result["status"] == "failed":

            failure_details = []

            for app in setup_result.get(
                "applications",
                [],
            ):

                if app["status"] == "failed":

                    failure_details.append(
                        f"Directory: {app.get('directory', '.')}\n"
                        f"Command: {app.get('command')}\n"
                        f"Exit code: {app.get('exit_code')}\n"
                        f"Output: {app.get('output', '')}"
                    )

            raise RuntimeError(
                "Dependency installation failed:\n"
                + (
                    "\n\n".join(failure_details)
                    if failure_details
                    else str(setup_result)
                )
            )

        # --------------------------------------------------
        # 7. RUN REPOSITORY TESTS
        # --------------------------------------------------

        repository_tests = run_tests(
            manager,
            sandbox_id,
            project_info["applications"],
            project_files,
        )

        execution_output = "\n".join(
            f"[tests in {directory}] "
            f"exit code {result['exit_code']}\n"
            f"{result['output']}"
            for directory, result in repository_tests.items()
        )

        # --------------------------------------------------
        # 8. START APPLICATIONS
        # --------------------------------------------------

        runner = ApplicationRunner(manager)

        # Stop previous servers before retrying.
        runner.stop_all(sandbox_id)

        application_result = runner.start_multiple(
            sandbox_id=sandbox_id,
            applications=project_info["applications"],
        )

        application_results = application_result["applications"]

        if application_result["status"] == "failed":

            raise RuntimeError(
                "One or more applications failed to start:\n"
                + "\n\n".join(
                    f"{app['directory']}: {app['error']}"
                    for app in application_results
                    if app["status"] == "failed"
                )
            )

        running = [
            app
            for app in application_results
            if app["status"] == "running"
        ]

        # Prefer frontend for browser inspection.
        frontend = next(
            (
                app
                for app in running
                if any(
                    word in app["directory"].lower()
                    for word in (
                        "client",
                        "frontend",
                        "web",
                    )
                )
            ),
            running[0] if running else None,
        )

        browser_url = (
            frontend["url"]
            if frontend
            else None
        )

        # --------------------------------------------------
        # 9. BROWSER VERIFICATION
        # --------------------------------------------------

        browser_results = run_browser_check(
            manager,
            sandbox_id,
            browser_url,
        )

        # --------------------------------------------------
        # 10. RETURN EXECUTION RESULTS
        # --------------------------------------------------

        return {
            "sandbox_id": sandbox_id,

            "workspace_status": "ready",

            "repository_status": state.get(
                "repository_status",
                "not_provided",
            ),

            "changed_files": changed_files,

            "project_info": project_info,

            "dependency_status": setup_result["status"],

            "dependency_installation_results": (
                setup_result.get("applications", [])
            ),

            "application_status": (
                application_result["status"]
                if application_result
                else "not_started"
            ),

            "application_url": browser_url,

            "application_results": application_results,

            "baseline_tests": baseline_tests,

            "repository_tests": repository_tests,

            "execution_output": execution_output,

            "execution_exit_code": 0,

            "execution_status": "completed",

            **browser_results,
        }

    except Exception as exc:

        return {
            "sandbox_id": sandbox_id,

            "execution_output": str(exc),

            "execution_exit_code": 1,

            "execution_status": "failed",

            "dependency_status": setup_result["status"],

            "dependency_installation_results": (
                setup_result.get("applications", [])
            ),

            "application_status": "failed",

            "application_results": application_results,

            "browser_status": "failed",

            "browser_console_errors": [],

            "browser_page_errors": [],

            "baseline_tests": baseline_tests,

            "repository_tests": {},
        }

# --------------------------------------------------
# TESTER AGENT
# --------------------------------------------------


def tester_node(state: AgentState):

    exit_code = state.get("execution_exit_code")

    output = state.get("execution_output", "")

    passed = (
        exit_code == 0
        and state.get("execution_status") == "completed"
    )

    # Check dependency installation.
    if state.get("dependency_status") == "failed":
        passed = False

    dependency_results = state.get(
        "dependency_installation_results",
        [],
    )

    for app in dependency_results:
        if app.get("status") == "failed":
            passed = False

    # Check application startup.
    if state.get("application_status") == "failed":
        passed = False

    application_results = state.get(
        "application_results",
        [],
    )

    for app in application_results:
        if app.get("status") == "failed":
            passed = False

    # Check browser execution.
    if state.get("browser_status") == "failed":
        passed = False

    console_errors = state.get(
        "browser_console_errors",
        [],
    )

    page_errors = state.get(
        "browser_page_errors",
        [],
    )

    if console_errors or page_errors:
        passed = False

    # Compare the repository's tests with their result before the change.
    baseline = state.get("baseline_tests") or {}
    tests = state.get("repository_tests") or {}

    def failed_before(directory):
        return baseline.get(directory, {}).get("exit_code", 0) != 0

    failing = [d for d, t in tests.items() if t["exit_code"] != 0]
    broken = [d for d in failing if not failed_before(d)]
    failing_before = [d for d in failing if failed_before(d)]

    # Tests that existed before the change must still exist.
    missing = [d for d in baseline if d not in tests]

    if broken or missing:
        passed = False

    # "passed" needs real evidence: tests ran, or the app was opened.
    has_evidence = (
        any(t["exit_code"] == 0 for t in tests.values())
        or state.get("browser_status") == "completed"
    )

    if not passed:
        verification_status = "failed"
    elif has_evidence and not failing_before:
        verification_status = "passed"
    else:
        verification_status = "not_verified"

    test_report = (
        f"\nVERIFICATION STATUS: {verification_status}\n"
        f"Test exit codes: { {d: t['exit_code'] for d, t in tests.items()} }\n"
        f"Tests broken by this change: {broken}\n"
        f"Tests already failing before the change: {failing_before}\n"
    )

    browser_status = state.get(
        "browser_status",
        "skipped",
    )

    # Build dependency installation report.
    dependency_report = ""

    if dependency_results:

        dependency_report += "\nDEPENDENCY INSTALLATION DETAILS:\n"

        for app in dependency_results:

            dependency_report += (
                f"\nDirectory: {app.get('directory', '.')}\n"
                f"Status: {app.get('status', 'unknown')}\n"
                f"Command: {app.get('command', 'unknown')}\n"
                f"Exit code: {app.get('exit_code')}\n"
                f"Output: {app.get('output', '')[:1000]}\n"
            )

    # Build application startup report.
    application_report = ""

    if application_results:

        application_report += "\nAPPLICATION STARTUP DETAILS:\n"

        for app in application_results:

            application_report += (
                f"\nDirectory: {app.get('directory', '.')}\n"
                f"Status: {app.get('status', 'unknown')}\n"
                f"Port: {app.get('port', 'unknown')}\n"
                f"URL: {app.get('url') or 'Not available'}\n"
            )

            if app.get("error"):
                application_report += (
                    f"Error: {app['error']}\n"
                )

    if passed:

        test_results = (
            f"{test_report}\n"
            f"Repository status: "
            f"{state.get('repository_status', 'not_provided')}\n"
            f"Project: {state.get('project_info', {})}\n"
            f"Dependency installation: "
            f"{state.get('dependency_status', 'unknown')}\n"
            f"Application status: "
            f"{state.get('application_status', 'not_started')}\n"
            f"{dependency_report}"
            f"{application_report}"
        )

        if browser_status == "completed":

            test_results += (
                "\nBROWSER CHECK COMPLETED.\n"
                f"Page title: {state.get('browser_title', '')}\n"
                f"Page content: "
                f"{state.get('browser_content', '')[:1500]}\n"
                f"Screenshot: "
                f"{state.get('browser_screenshot', '')}\n"
                f"Console errors: {console_errors}\n"
                f"Page errors: {page_errors}\n"
            )

        else:

            test_results += "\nBrowser check skipped.\n"

  

    else:

        test_results = (
            "VERIFICATION FAILED.\n"
            f"{test_report}"
            f"Exit code: {exit_code}\n"
            f"Execution output:\n{output[-700:]}\n"
            f"Dependency status: "
            f"{state.get('dependency_status')}\n"
            f"Application status: "
            f"{state.get('application_status')}\n"
            f"Browser status: {browser_status}\n"
            f"Console errors: {console_errors}\n"
            f"Page errors: {page_errors}\n"
            f"{dependency_report}"
            f"{application_report}"
        )

    return {
        "test_results": test_results,
        "verification_status": verification_status,
        # None = not verified: no retry, but not a pass either.
        "tests_passed": (
            None if verification_status == "not_verified" else passed
        ),
    }

# --------------------------------------------------
# DEBUGGER AGENT
# --------------------------------------------------

def debugger_node(state: AgentState):

    llm = get_llm()

    response = invoke_llm_with_retry(llm, [
        ("system", DEBUGGER_PROMPT),
        (
            "human",
            f"""
ORIGINAL TASK:
{state["task"][:1000]}

REPOSITORY CONTEXT:
{state.get("repository_context", "")[:1500]}

IMPLEMENTATION PLAN:
{state.get("plan", "")[:1500]}

GENERATED CODE:
{state.get("code_changes", "")[:3500]}

REVIEW FEEDBACK:
{state.get("review_feedback", "")[:1200]}

EXECUTION AND TEST RESULTS:
{state.get("test_results", "")[:1200]}

Suggest specific corrections for the Coder.
"""
        ),
    ])

    return {
        "review_feedback": response_text(response),
        "retry_count": state.get("retry_count", 0) + 1,
    }


# --------------------------------------------------
# FINAL RESPONSE
# --------------------------------------------------


def final_response_node(state: AgentState):

    sandbox_id = state.get("sandbox_id")

    dependency_results = state.get(
        "dependency_installation_results",
        [],
    )

    application_results = state.get(
        "application_results",
        [],
    )

    if (
        state.get("tests_passed")
        and state.get("is_approved")
    ):

        message = (
            "IMPLEMENTATION COMPLETED SUCCESSFULLY.\n\n"
            "Code review: Approved\n"
            "Docker verification: Passed\n"
        )

        if state.get("repository_status") == "cloned":
            message += "Repository: Cloned successfully\n"

        message += (
            f"Dependency installation: "
            f"{state.get('dependency_status', 'unknown')}\n"
        )

        if dependency_results:

            message += "\nDEPENDENCY INSTALLATION RESULTS:\n"

            for app in dependency_results:
                message += (
                    f"- {app.get('directory', '.')}: "
                    f"{app.get('status', 'unknown')}\n"
                )

        message += (
            f"\nApplication status: "
            f"{state.get('application_status', 'not_started')}\n"
        )

        if application_results:

            message += "\nAPPLICATION STARTUP RESULTS:\n"

            for app in application_results:

                message += (
                    f"- Directory: {app.get('directory', '.')}\n"
                    f"  Status: {app.get('status', 'unknown')}\n"
                    f"  Port: {app.get('port', 'unknown')}\n"
                    f"  URL: {app.get('url') or 'Not available'}\n"
                )

                if app.get("error"):
                    message += f"  Error: {app['error']}\n"

        elif state.get("application_url"):

            message += (
                f"Application URL: "
                f"{state['application_url']}\n"
            )

        if state.get("browser_status") == "completed":
            message += (
                "\nBrowser inspection: Completed successfully\n"
                f"Page title: {state.get('browser_title', '')}\n"
            )

        else:
            message += (
                "\nBrowser inspection: "
                f"{state.get('browser_status', 'skipped')}\n"
            )

    elif (
        state.get("is_approved")
        and state.get("verification_status") == "not_verified"
    ):

        message = (
            "CODE GENERATED AND REVIEWED, BUT NOT VERIFIED.\n"
            "No passing tests or runnable application were found. "
            "Please review the change yourself.\n\n"
            f"{state.get('test_results', '')}"
        )

    elif state.get("workspace_status") == "failed":

        message = (
            "WORKSPACE PREPARATION FAILED.\n"
            "Check repository cloning and Docker errors.\n"
            f"Details: {state.get('execution_output', '')}"
        )

    elif state.get("is_approved"):

        message = (
            "CODE REVIEW APPROVED, BUT VERIFICATION FAILED.\n\n"
            f"Execution status: "
            f"{state.get('execution_status', 'unknown')}\n"
            f"Dependency status: "
            f"{state.get('dependency_status', 'unknown')}\n"
            f"Application status: "
            f"{state.get('application_status', 'unknown')}\n"
            f"Browser status: "
            f"{state.get('browser_status', 'unknown')}\n\n"
            f"Execution details:\n"
            f"{state.get('execution_output', '')}\n\n"
            f"Test results:\n"
            f"{state.get('test_results', '')}"
        )

    else:

        message = (
            "IMPLEMENTATION COULD NOT BE APPROVED.\n\n"
            f"Review feedback:\n"
            f"{state.get('review_feedback', '')}\n\n"
            f"Test results:\n"
            f"{state.get('test_results', '')}"
        )

    return {
        "final_response": message,
        "sandbox_id": sandbox_id,
    }
