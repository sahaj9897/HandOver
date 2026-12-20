from typing import Any, NotRequired, TypedDict


class AgentState(TypedDict):

    # User request
    task: str

    # Repository
    repository_url: NotRequired[str]
    repository_branch: NotRequired[str]
    repository_status: NotRequired[str]
    repository_context: NotRequired[str]
    workspace_status: NotRequired[str]

    # Planning and coding
    plan: NotRequired[str]
    code_changes: NotRequired[str]
    changed_files: NotRequired[list[str]]
    dependency_installation_results: NotRequired[list[dict[str, Any]]]

    # Code review
    review_feedback: NotRequired[str]
    is_approved: NotRequired[bool]

    # Docker sandbox
    sandbox_id: NotRequired[str]
    execution_output: NotRequired[str]
    execution_exit_code: NotRequired[int]
    execution_status: NotRequired[str]

    # Project analysis
    project_info: NotRequired[dict[str, Any]]
    dependency_status: NotRequired[str]

    # Application
    application_status: NotRequired[str]
    application_url: NotRequired[str]
    application_results: NotRequired[list[dict[str, Any]]]

    # Browser
    browser_status: NotRequired[str]
    browser_url: NotRequired[str]
    browser_title: NotRequired[str]
    browser_content: NotRequired[str]
    browser_screenshot: NotRequired[str]
    browser_console_errors: NotRequired[list[str]]
    browser_page_errors: NotRequired[list[str]]

    # Testing
    test_results: NotRequired[str]
    tests_passed: NotRequired[bool | None]
    baseline_tests: NotRequired[dict[str, Any]]
    repository_tests: NotRequired[dict[str, Any]]
    verification_status: NotRequired[str]

    # Debugging
    retry_count: NotRequired[int]
    max_retries: NotRequired[int]
    errors: NotRequired[list[str]]

    # Final result
    final_response: NotRequired[str]