from typing import Any, NotRequired, TypedDict


class AgentState(TypedDict):

    # Request
    task: str
    sandbox_id: str
    repository_url: NotRequired[str | None]
    repository_branch: NotRequired[str | None]
    user_feedback: NotRequired[str]      # from "Request changes"
    previous_patch: NotRequired[str]

    # Workspace
    workspace_status: NotRequired[str]
    error: NotRequired[str]
    base_commit: NotRequired[str]
    notes: NotRequired[list[str]]

    # Plan
    mode: NotRequired[str]               # "change", "test" or "blocked"
    plan_files: NotRequired[list[Any]]
    plan: NotRequired[str]

    # Change
    summary: NotRequired[str]
    has_changes: NotRequired[bool]
    feedback: NotRequired[str]
    review: NotRequired[dict[str, Any]]
    review_round: NotRequired[int]

    # Verification
    project: NotRequired[dict[str, Any]]
    install_checks: NotRequired[list[dict[str, Any]]]
    baseline_tests: NotRequired[dict[str, Any]]
    baseline_apps: NotRequired[list[dict[str, Any]]]
    agent_checks: NotRequired[list[dict[str, Any]]]
    not_tested: NotRequired[list[str]]
    checks: NotRequired[list[dict[str, Any]]]
    screenshot: NotRequired[str | None]
    verification_status: NotRequired[str]  # verified, failed, incomplete
    verification_reason: NotRequired[str]
    retry_count: NotRequired[int]

    # Result
    final_response: NotRequired[str]
    result: NotRequired[dict[str, Any]]
