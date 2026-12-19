
import os
import json
import uuid
import random
import time

from pathlib import PurePosixPath
from langchain.chat_models import init_chat_model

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

    command = (
        "find . -type f "
        "-not -path './.git/*' "
        "-not -path './node_modules/*' "
        "-not -path './.venv/*' "
        "-not -path './venv/*' "
        "-not -path './__pycache__/*' "
        "-not -path './dist/*' "
        "-not -path './build/*' "
        "-not -path './.next/*' "
        "-not -path './coverage/*' "
        "| sed 's|^./||' | head -1000"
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

    return [
        path.strip()
        for path in result.get("output", "").splitlines()
        if path.strip()
    ]


# --------------------------------------------------
# REPOSITORY CONTEXT BUILDER
# --------------------------------------------------

def build_repository_context(manager, sandbox_id):

    files = scan_repository(manager, sandbox_id)

    important_names = {
        "package.json",
        "pyproject.toml",
        "requirements.txt",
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

    selected_files = []

    # Include configuration and documentation files.
    for path in files:

        name = PurePosixPath(path).name

        if name in important_names:
            selected_files.append(path)

    # Include representative source files.
    for path in files:

        parsed = PurePosixPath(path)

        if parsed.suffix.lower() not in source_extensions:
            continue

        if path in selected_files:
            continue

        selected_files.append(path)

        if len(selected_files) >= 12:
            break

    context_parts = []

    total_chars = 0
    max_total_chars = 3000
    max_file_chars = 600

    context_parts.append("REPOSITORY FILE TREE:")
    context_parts.append("\n".join(files[:60]))

    context_parts.append("\nRELEVANT FILE CONTENTS:")

    # Read selected files from the Docker workspace.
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

def coder_node(state: AgentState):

    llm = get_llm()

    response = invoke_llm_with_retry(llm, [
        ("system", CODER_PROMPT),
        (
            "human",
            f"""
ORIGINAL TASK:
{state["task"][:1000]}

REPOSITORY CONTEXT:
{state.get("repository_context", "")[:3000]}

IMPLEMENTATION PLAN:
{state.get("plan", "")[:1500]}

PREVIOUS IMPLEMENTATION:
{state.get("code_changes", "")[:3500]}

REVIEW AND DEBUG FEEDBACK:
{state.get("review_feedback", "")[:1200]}

PREVIOUS EXECUTION RESULTS:
{state.get("test_results", "")[:1200]}

Generate the complete corrected implementation.

Return only this JSON structure:
{{"files":[{{"path":"relative/path","content":"complete file content"}}]}}
"""
        ),
    ])

    return {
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

    raw_code = raw_code.strip()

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

    data = json.loads(raw_code[start:end + 1])

    files = data.get("files")

    if not isinstance(files, list) or not files:
        raise ValueError("Coder returned no files.")

    if len(files) > 30:
        raise ValueError(
            "Too many files in one implementation."
        )

    validated_files = []

    for file in files:

        if not isinstance(file, dict):
            raise ValueError("Invalid file entry.")

        path = file.get("path")
        content = file.get("content")

        if not isinstance(path, str):
            raise ValueError(
                "Each file needs a string path."
            )

        if not isinstance(content, str):
            raise ValueError(
                "Each file needs string content."
            )

        path = path.strip().replace("\\", "/")

        if not path:
            raise ValueError("Empty file path.")

        parsed_path = PurePosixPath(path)

        if (
            parsed_path.is_absolute()
            or ".." in parsed_path.parts
            or not parsed_path.parts
        ):
            raise ValueError(
                f"Unsafe file path: {path}"
            )

        if len(content) > 200_000:
            raise ValueError(
                f"File too large: {path}"
            )

        validated_files.append({
            "path": path,
            "content": content,
        })

    return validated_files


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

    console_errors = manager.get_console_logs(sandbox_id)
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

    try:

        if not sandbox_id:
            raise RuntimeError(
                "Executor received no prepared sandbox."
            )

        if state.get("workspace_status") != "ready":
            raise RuntimeError(
                "Workspace is not ready."
            )

        # Repository was already cloned before Planner.
        # Never clone it again during execution or retries.

        files = parse_code_changes(
            state["code_changes"]
        )

        # Apply generated changes to existing workspace.
        for file in files:

            manager.write_file(
                sandbox_id,
                file["path"],
                file["content"],
            )

        changed_files = [
            file["path"]
            for file in files
        ]

        # Scan repository after applying changes.
        project_files = scan_repository(
            manager,
            sandbox_id,
        )

        project_info = detect_project(project_files)

        # Read package.json for Node projects.
        package_json = None

        if project_info["type"] == "node":

            package_json = manager.read_file(
                sandbox_id,
                "package.json",
            )

        # Install dependencies.
        setup_result = install_dependencies(
            manager,
            sandbox_id,
            project_info,
        )

        if setup_result["status"] == "failed":
            raise RuntimeError(
                "Dependency installation failed:\n"
                + setup_result.get("output", "")
            )

        # Python syntax verification.
        execution_output = ""
        execution_exit_code = 0

        if project_info["type"] == "python":

            result = manager.execute_command(
                sandbox_id,
                "python -m compileall -q .",
            )

            execution_output = result.get("output", "")
            execution_exit_code = result.get("exit_code")

            if execution_exit_code != 0:
                raise RuntimeError(
                    "Python syntax verification failed:\n"
                    + execution_output
                )

        # Start supported applications.
        application_result = None

        if (
            project_info["type"] == "node"
            or project_info.get("framework") == "django"
        ):

            runner = ApplicationRunner(manager)

            application_result = runner.start(
                sandbox_id=sandbox_id,
                project_info=project_info,
                package_json=package_json,
            )

        # Determine browser URL.
        browser_url = (
            state.get("browser_url")
            or (
                application_result["url"]
                if application_result
                else None
            )
        )

        # Inspect application using browser.
        browser_results = run_browser_check(
            manager,
            sandbox_id,
            browser_url,
        )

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
            "execution_output": execution_output,
            "execution_exit_code": execution_exit_code,
            "execution_status": "completed",
            "application_status": (
                application_result["status"]
                if application_result
                else "not_started"
            ),
            "application_url": (
                application_result["url"]
                if application_result
                else None
            ),
            **browser_results,
        }

    except Exception as exc:

        return {
            "sandbox_id": sandbox_id,
            "execution_output": str(exc),
            "execution_exit_code": 1,
            "execution_status": "failed",
            "dependency_status": "failed",
            "application_status": "failed",
            "browser_status": "failed",
            "browser_console_errors": [],
            "browser_page_errors": [],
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

    if state.get("dependency_status") == "failed":
        passed = False

    if state.get("application_status") == "failed":
        passed = False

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

    browser_status = state.get(
        "browser_status",
        "skipped",
    )

    if passed:

        test_results = (
            "DOCKER VERIFICATION PASSED.\n"
            f"Repository status: "
            f"{state.get('repository_status', 'not_provided')}\n"
            f"Project: {state.get('project_info', {})}\n"
            f"Dependency installation: "
            f"{state.get('dependency_status', 'unknown')}\n"
            f"Application status: "
            f"{state.get('application_status', 'not_started')}\n"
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

        test_results += (
            "\nFull application-specific automated tests "
            "are not yet implemented."
        )

    else:

        test_results = (
            "VERIFICATION FAILED.\n"
            f"Exit code: {exit_code}\n"
            f"Execution output:\n{output[:1500]}\n"
            f"Dependency status: "
            f"{state.get('dependency_status')}\n"
            f"Application status: "
            f"{state.get('application_status')}\n"
            f"Browser status: {browser_status}\n"
            f"Console errors: {console_errors}\n"
            f"Page errors: {page_errors}\n"
        )

    return {
        "test_results": test_results,
        "tests_passed": passed,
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

    if (
        state.get("tests_passed")
        and state.get("is_approved")
    ):

        message = (
            "Implementation reviewed successfully. "
            "Docker verification passed."
        )

        if state.get("repository_status") == "cloned":
            message += " GitHub repository was cloned successfully."

        if state.get("browser_status") == "completed":
            message += " Browser inspection completed successfully."

        message += (
            " Full application-specific automated tests "
            "are not yet implemented."
        )

    elif state.get("workspace_status") == "failed":

        message = (
            "Workspace preparation failed. "
            "Check repository cloning and Docker errors."
        )

    elif state.get("is_approved"):

        message = (
            "Code review approved, but verification failed. "
            "Check execution and test results."
        )

    else:

        message = (
            "Implementation could not be approved. "
            "Review the feedback before proceeding."
        )

    return {
        "final_response": message,
        "sandbox_id": sandbox_id,
    }
