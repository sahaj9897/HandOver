"""The steps of a HandOver task. See graph.py for their order."""

from langchain_core.runnables import RunnableConfig

from app.agents.llm import LLMQuotaError, RequestTooLarge, get_llm
from app.agents.loop import FinishRejected, Tool, run_loop
from app.agents.prompts import (
    CODER_PROMPT,
    DEBUGGER_PROMPT,
    PLANNER_PROMPT,
    REVIEWER_PROMPT,
    TESTER_PROMPT,
)
from app.agents.state import AgentState
from app.agents.tester import CheckRunner
from app.agents.tools import Workspace
from app.agents.verification import (
    MANIFESTS,
    app_checks,
    clean,
    compare_with_baseline,
    install,
    judge,
    list_repo_files,
    make_check,
    start_apps,
    task_is_proven,
    test_checks,
)
from app.core.config import settings
from app.sandbox.application_runner import ApplicationRunner
from app.sandbox.git_workspace import GitWorkspace
from app.sandbox.manager import SandboxManager
from app.sandbox.repository_cloner import RepositoryCloner
from app.sandbox.verifier import check_syntax, run_tests

TEXT = {"type": "string"}
TEXT_LIST = {"type": "array", "items": TEXT}

_sandbox_manager = None


def get_sandbox_manager():
    global _sandbox_manager
    if _sandbox_manager is None:
        _sandbox_manager = SandboxManager()
    return _sandbox_manager


def emitter(config):
    """Progress reporting. The runner stores these events for the UI."""
    emit = (config or {}).get("configurable", {}).get("emit")
    return emit or (lambda kind, text, data=None: None)


def optional_loop(notes, agent, *args, **kwargs):
    """
    Run an agent that the task can live without. If the LLM quota ends here,
    the finished work is kept and the user is told.
    """
    try:
        return run_loop(*args, agent=agent, **kwargs)
    except (LLMQuotaError, RequestTooLarge) as exc:
        notes.append(f"{agent} could not run: {clean(exc, 300)}")
        return None


def short(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[:limit] + "\n[...cut...]"


# ------------------------------------------------------------------
# Workspace
# ------------------------------------------------------------------

def prepare_workspace_node(state: AgentState, config: RunnableConfig):
    emit = emitter(config)
    manager = get_sandbox_manager()
    sandbox_id = state["sandbox_id"]
    emit("step", "Creating the sandbox and cloning the repository.")

    try:
        manager.create_sandbox(sandbox_id)

        if state.get("repository_url"):
            RepositoryCloner().clone(
                manager=manager,
                sandbox_id=sandbox_id,
                repository_url=state["repository_url"],
                branch=state.get("repository_branch"),
                # Passed through config, so it is never saved with the state.
                access_token=config["configurable"].get("access_token"),
            )

        repo = GitWorkspace(manager, sandbox_id)
        base = repo.start()
        notes = []

        if state.get("previous_patch"):
            if repo.apply_patch(state["previous_patch"]):
                notes.append("Continued from the previous change.")
            else:
                notes.append(
                    "The branch has moved on, so the previous change was "
                    "made again from the start."
                )

        return {
            "workspace_status": "ready", "base_commit": base, "notes": notes,
        }

    except Exception as exc:
        return {"workspace_status": "failed", "error": clean(exc, 1500)}


def setup_project_node(state: AgentState, config: RunnableConfig):
    """Install packages and run the repository's tests before any change."""
    emit = emitter(config)
    manager, sandbox_id = get_sandbox_manager(), state["sandbox_id"]
    repo = GitWorkspace(manager, sandbox_id)

    emit("step", "Installing packages.")
    project, checks = install(manager, sandbox_id)
    baseline = {}

    if state["mode"] == "change":
        emit("step", "Running the existing tests before the change.")
        # A continued task already has edits. Test the original code.
        repo.snapshot(state["base_commit"])
        repo.visit(state["base_commit"])
        baseline = run_tests(
            manager, sandbox_id, project["applications"],
            list_repo_files(manager, sandbox_id),
        )
        # This also removes files that installs and tests wrote.
        repo.visit("handover-work")

    return {
        "project": project, "install_checks": checks,
        "baseline_tests": baseline,
    }


# ------------------------------------------------------------------
# Planner
# ------------------------------------------------------------------

def planner_node(state: AgentState, config: RunnableConfig):
    emit = emitter(config)
    emit("step", "Planner is reading the repository.")
    workspace = Workspace(get_sandbox_manager(), state["sandbox_id"])

    def submit(mode, plan, files=None, **_):
        if mode not in ("change", "test", "blocked"):
            raise FinishRejected('mode must be "change", "test" or "blocked".')
        if not str(plan).strip():
            raise FinishRejected("The plan is empty.")
        return {
            "mode": mode, "plan": plan,
            "plan_files": list(files or [])[:6],
        }

    feedback = state.get("user_feedback")
    user = f"TASK:\n{short(state['task'], 4000)}\n\n"

    if feedback:
        user += (
            "The user reviewed an earlier version of this change and asks:\n"
            f"{short(feedback, 2000)}\nPlan only what is still needed.\n\n"
        )

    workspace.focus_on(state["task"], feedback)
    code = workspace.excerpts()
    if code:
        user += f"CODE THAT THE TASK MENTIONS:\n{code}\n\n"
    user += workspace.overview(
        f"{state['task']} {feedback or ''}", 2000 if code else 5000
    )

    result = run_loop(
        get_llm(), PLANNER_PROMPT, user, workspace.read_tools(),
        Tool(
            "submit_plan", "Finish planning.",
            {
                "mode": {**TEXT, "enum": ["change", "test", "blocked"]},
                "plan": TEXT,
                # Plain text is what models write most reliably.
                "files": {
                    "type": "array", "items": TEXT,
                    "description": 'Places to change: "src/a.js:10-20"',
                },
            },
            submit, ("mode", "plan"),
        ),
        settings.AGENT_PLANNER_STEPS, emit, "Planner",
    ) or {"mode": "change", "plan": "Do the task as the user wrote it."}

    if feedback and result["mode"] == "test":
        result["mode"] = "change"

    emit("plan", result["plan"], {"mode": result["mode"]})
    return result


# ------------------------------------------------------------------
# Coder
# ------------------------------------------------------------------

def coder_node(state: AgentState, config: RunnableConfig):
    emit = emitter(config)
    manager, sandbox_id = get_sandbox_manager(), state["sandbox_id"]
    workspace = Workspace(manager, sandbox_id)
    repo, base = workspace.repo, state["base_commit"]
    notes = list(state.get("notes", []))
    retry = bool(state.get("feedback"))

    emit("step", "Coder is fixing the problems." if retry
         else "Coder is making the change.")

    def finish(summary, **_):
        paths = repo.changed_paths(base)
        errors = check_syntax(manager, sandbox_id, paths)
        if errors:
            raise FinishRejected(f"fix this first:\n{errors[-1000:]}")
        if not repo.diff(base).strip():
            raise FinishRejected("you have not changed any file.")
        return {"summary": summary}

    user = (
        f"TASK:\n{short(state['task'], 4000)}\n\n"
        f"PLAN:\n{short(state['plan'], 2500)}\n\n"
    )
    if state.get("user_feedback"):
        user += f"THE USER ASKS FOR:\n{short(state['user_feedback'], 2000)}\n\n"
    if state.get("feedback"):
        user += f"FIX THESE PROBLEMS:\n{short(state['feedback'], 3000)}\n\n"

    current = repo.diff(base)
    if current.strip():
        user += f"YOUR CHANGES SO FAR:\n{short(current, 4000)}\n\n"

    # Show the code at once. This saves several searches.
    workspace.focus_on(
        state["task"], state["plan"], state.get("user_feedback"),
        state.get("feedback"), places=state.get("plan_files") or [],
    )
    code = workspace.excerpts()
    if code:
        user += f"THE CODE, AS IT IS NOW:\n{code}"
    elif not current.strip():
        user += workspace.overview(state["task"] + " " + state["plan"], 2500)

    def blocked(reason, **_):
        if repo.diff(base).strip():
            raise FinishRejected("you already changed files. Finish the work.")
        return {"blocked": reason}

    tools = workspace.read_tools() + workspace.edit_tools()
    finish_tool = Tool(
        "finish_work", "Finish. Only when the whole task is done.",
        {"summary": TEXT}, finish, ("summary",),
    )
    arguments = (
        get_llm(), CODER_PROMPT, user, tools,
        [finish_tool, Tool(
            "report_blocked",
            "Stop, because the code for this task is not in this repository.",
            {"reason": TEXT}, blocked, ("reason",),
        )],
        settings.AGENT_CODER_STEPS, emit,
    )

    if current.strip():
        result = optional_loop(notes, "Coder", *arguments)
    else:
        result = run_loop(*arguments, agent="Coder")

    if result and result.get("blocked"):
        return {"has_changes": False, "error": result["blocked"]}

    if result is None:
        notes.append("The Coder used all its steps before it finished.")

    for note in repo.snapshot(base):
        if note not in notes:
            notes.append(note)

    return {
        "summary": (result or {}).get("summary") or state.get("summary", ""),
        "has_changes": bool(
            repo.git(f"diff --name-only {base} HEAD").strip()
        ),
        "feedback": "",
        "notes": notes,
    }


# ------------------------------------------------------------------
# Reviewer
# ------------------------------------------------------------------

def reviewer_node(state: AgentState, config: RunnableConfig):
    emit = emitter(config)
    emit("step", "Reviewer is reading the diff.")
    workspace = Workspace(get_sandbox_manager(), state["sandbox_id"])
    base = state["base_commit"]
    notes = list(state.get("notes", []))

    def submit(status, reason="", issues=None, **_):
        issues = [
            i if isinstance(i, dict) else {"file": "", "problem": str(i)}
            for i in issues or []
        ]
        if status == "rejected" and not issues:
            raise FinishRejected("name the file and the problem in issues.")
        return {
            "status": "approved" if status == "approved" else "rejected",
            "reason": reason, "issues": issues,
        }

    diff = workspace.repo.git(f"diff --no-renames {base} HEAD")
    budget = settings.AGENT_CONTEXT_CHARS // 2
    user = (
        f"TASK:\n{short(state['task'], 3000)}\n\n"
        f"PLAN:\n{short(state['plan'], 1200)}\n\nDIFF:\n{short(diff, budget)}"
    )
    if len(diff) > budget:
        user += (
            "\nThe diff is longer than this. Read the rest with read_diff: "
            + ", ".join(workspace.repo.changed_paths(base))
        )

    review = optional_loop(
        notes, "Reviewer",
        get_llm(), REVIEWER_PROMPT, user,
        workspace.read_tools() + [Tool(
            "read_diff", "Read the diff of one file.", {"path": TEXT},
            lambda path, **_: short(workspace.repo.diff(base, path), 6000),
            ("path",),
        )],
        Tool(
            "submit_review", "Finish the review.",
            {
                "status": {**TEXT, "enum": ["approved", "rejected"]},
                "reason": TEXT,
                "issues": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"file": TEXT, "problem": TEXT},
                    "required": ["file", "problem"],
                }},
            },
            submit, ("status", "reason"),
        ),
        settings.AGENT_REVIEWER_STEPS, emit,
    ) or {"status": "not_finished", "reason": "", "issues": []}

    emit("review", f"Review: {review['status']}. {review['reason']}", review)
    rejected = review["status"] == "rejected"

    return {
        "review": review,
        "review_round": state.get("review_round", 0) + (1 if rejected else 0),
        "notes": notes,
        "feedback": "\n".join(
            f"- {i.get('file')}: {i.get('problem')}" for i in review["issues"]
        ) if rejected else "",
    }


# ------------------------------------------------------------------
# Verification
# ------------------------------------------------------------------

def verify_node(state: AgentState, config: RunnableConfig):
    emit = emitter(config)
    manager, sandbox_id = get_sandbox_manager(), state["sandbox_id"]
    repo, base = GitWorkspace(manager, sandbox_id), state["base_commit"]
    changing = state["mode"] == "change"
    notes = list(state.get("notes", []))
    checks, project = [], state["project"]
    update = {"feedback": ""}

    # 1. Syntax and packages
    changed = []
    if changing:
        changed = repo.git(
            f"diff --name-only --diff-filter=d {base} HEAD"
        ).splitlines()
        errors = check_syntax(manager, sandbox_id, changed)
        checks.append(make_check(
            "Syntax of changed files", "syntax",
            "failed" if errors else "passed", errors,
        ))

    if any(path.split("/")[-1] in MANIFESTS for path in changed):
        emit("step", "Installing the changed packages.")
        project, installed = install(manager, sandbox_id)
        checks += installed
    else:
        for check in state["install_checks"]:
            check = dict(check)
            if check["status"] == "failed" and changing:
                check["status"] = "preexisting"
            checks.append(check)

    # 2. The repository's own tests
    emit("step", "Running the repository's tests.")
    found, _ = test_checks(
        manager, sandbox_id, project, state.get("baseline_tests")
    )
    checks += found

    # 3. Start the apps and open their pages
    emit("step", "Starting the applications.")
    apps = start_apps(manager, sandbox_id, project)
    running, image = app_checks(manager, sandbox_id, apps, screenshot=True)

    if changing and any(c["status"] == "failed" for c in running):
        before = state.get("baseline_apps")
        if before is None:
            emit("step", "Checking if this was already broken before.")
            before = original_app_checks(repo, base, project)
            update["baseline_apps"] = before
            apps = start_apps(manager, sandbox_id, project)
        compare_with_baseline(running, before)

    checks += running

    # 4. Checks for this task, chosen by the Tester
    runner = CheckRunner(manager, sandbox_id, apps)

    if runner.apps:
        if state.get("agent_checks"):
            emit("step", "Running the same checks again.")
            runner.replay(state["agent_checks"])
        else:
            result = run_tester(state, runner, notes, emit)
            update["not_tested"] = result

    saved = list(runner.records.values())
    if not runner.apps:
        # The apps no longer start, so earlier checks prove nothing now.
        saved = state.get("agent_checks", [])
    else:
        checks += [record["check"] for record in saved]

    ApplicationRunner(manager).stop_all(sandbox_id)
    repo.restore_snapshot()

    status, reason = judge(
        checks,
        state.get("review") if changing else None,
        not changing
        or task_is_proven(checks, changed, state.get("baseline_tests")),
    )
    emit("verification", reason, {"status": status})

    return {
        **update,
        "project": project,
        "checks": checks,
        "agent_checks": saved,
        "screenshot": image,
        "verification_status": status,
        "verification_reason": reason,
        "notes": notes,
    }


def original_app_checks(repo, base, project):
    """The same app checks on the original code."""
    manager, sandbox_id = repo.manager, repo.sandbox_id
    repo.visit(base)
    try:
        apps = start_apps(manager, sandbox_id, project)
        return app_checks(manager, sandbox_id, apps)[0]
    except Exception:
        return []
    finally:
        ApplicationRunner(manager).stop_all(sandbox_id)
        repo.visit("handover-work")


def run_tester(state, runner, notes, emit):
    emit("step", "Tester is choosing checks for this task.")
    workspace = Workspace(runner.manager, runner.sandbox_id)

    user = f"TASK:\n{short(state['task'], 3000)}\n\nRUNNING APPS:\n" + "\n".join(
        f"- {name} at {app['url']}" + (" (frontend)" if app["frontend"] else "")
        for name, app in runner.apps.items()
    )

    if state["mode"] == "change":
        diff = workspace.repo.git(f"diff --no-renames {state['base_commit']} HEAD")
        user += f"\n\nTHE CHANGE TO TEST:\n{short(diff, 4000)}"
    else:
        user += "\n\n" + workspace.overview(
            "route router app.get app.post fetch login", 2000
        )

    def finish(not_tested=None, **_):
        return {"not_tested": [str(item) for item in not_tested or []]}

    result = optional_loop(
        notes, "Tester",
        get_llm(), TESTER_PROMPT, user,
        workspace.read_tools() + runner.tools(),
        Tool(
            "finish_testing", "Finish. List what could not be tested.",
            {"not_tested": TEXT_LIST}, finish,
        ),
        settings.AGENT_TESTER_STEPS, emit,
    )
    return (result or {}).get("not_tested", [])


# ------------------------------------------------------------------
# Debugger
# ------------------------------------------------------------------

def debugger_node(state: AgentState, config: RunnableConfig):
    emit = emitter(config)
    emit("step", "Debugger is looking for the cause.")
    workspace = Workspace(get_sandbox_manager(), state["sandbox_id"])
    notes = list(state.get("notes", []))
    failed = [c for c in state["checks"] if c["status"] == "failed"]

    evidence = "\n\n".join(
        f"FAILED: {c['name']}\n{clean(c['detail'], 1800)}" for c in failed[:4]
    )
    diff = workspace.repo.git(f"diff --no-renames {state['base_commit']} HEAD")

    def submit(cause, instructions, wrong_checks=None, **_):
        return {
            "cause": cause, "instructions": instructions,
            "wrong_checks": wrong_checks or [],
        }

    result = optional_loop(
        notes, "Debugger",
        get_llm(), DEBUGGER_PROMPT,
        f"TASK:\n{short(state['task'], 2000)}\n\n{evidence}\n\n"
        f"THE CHANGE:\n{short(diff, 4000)}",
        workspace.read_tools() + [workspace.command_tool()],
        Tool(
            "submit_diagnosis", "Finish with the cause and the fix to make.",
            {"cause": TEXT, "instructions": TEXT, "wrong_checks": TEXT_LIST},
            submit, ("cause", "instructions"),
        ),
        settings.AGENT_DEBUGGER_STEPS, emit,
    ) or {"cause": "", "instructions": "Fix the failed checks.",
          "wrong_checks": []}

    # Anything the Debugger ran must not end up in the change.
    workspace.repo.restore_snapshot()

    if result["cause"]:
        emit("diagnosis", result["cause"])

    agent_checks = []
    for record in state.get("agent_checks", []):
        if (
            record["spec"]["name"] in result["wrong_checks"]
            and not record.get("withdrawn")
        ):
            check = {
                **record["check"], "status": "incomplete",
                "detail": f"The agent says this check was wrong: "
                f"{result['cause']}\n{record['check']['detail']}",
            }
            record = {**record, "check": check, "withdrawn": True}
        agent_checks.append(record)

    remaining = [
        c["name"] for c in failed if c["name"] not in result["wrong_checks"]
        or c.get("written_by") != "tester"
    ]

    return {
        "agent_checks": agent_checks,
        "retry_count": state.get("retry_count", 0) + 1,
        "notes": notes,
        # Nothing left to fix: go straight back to verification.
        "feedback": (
            f"{result['cause']}\n{result['instructions']}\n\n"
            f"EVIDENCE:\n{clean(evidence, 1800)}" if remaining else ""
        ),
    }


# ------------------------------------------------------------------
# Result
# ------------------------------------------------------------------

def final_response_node(state: AgentState, config: RunnableConfig):
    result = {
        "mode": state.get("mode"),
        "plan": state.get("plan"),
        "summary": state.get("summary", ""),
        "base_commit": state.get("base_commit"),
        "repository_url": state.get("repository_url"),
        "repository_branch": state.get("repository_branch"),
        "review": state.get("review"),
        "checks": state.get("checks", []),
        "not_tested": state.get("not_tested", []),
        "verification_status": state.get("verification_status"),
        "verification_reason": state.get("verification_reason"),
        "screenshot": state.get("screenshot"),
        "retry_count": state.get("retry_count", 0),
        "notes": state.get("notes", []),
        "changes": [],
    }

    if state.get("workspace_status") != "ready":
        outcome = "failed"
        message = f"The workspace could not be prepared.\n{state.get('error')}"

    elif state["mode"] == "blocked":
        outcome = "failed"
        message = f"HandOver could not do this task.\n{state['plan']}"

    elif state["mode"] == "test":
        outcome = "completed"
        message = (
            "Testing finished. No files were changed.\n"
            + state["verification_reason"]
        )

    elif not state.get("has_changes"):
        outcome = "failed"
        message = (
            f"HandOver could not do this task.\n{state['error']}"
            if state.get("error") else
            "The agent did not make any change. The steps below show the "
            "problems it had."
        )

    else:
        repo = GitWorkspace(get_sandbox_manager(), state["sandbox_id"])
        collected = repo.collect(state["base_commit"])
        result["changes"] = collected["changes"]
        result["changes_hash"] = collected["changes_hash"]
        # Keys that start with "_" never leave the backend.
        result["_files"] = collected["files"]
        result["_patch"] = collected["patch"]
        outcome = "awaiting_approval"
        message = "The change is ready for your review.\n" + state.get(
            "verification_reason", ""
        )

    result["outcome"] = outcome
    result["final_response"] = message
    return {"result": result, "final_response": message}
