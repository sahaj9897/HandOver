
from typing import TypedDict


class AgentState(TypedDict):
    # Original user request
    task: str

    # Planner output
    plan: str

    # Coder output
    code_changes: str

    # Reviewer output
    review_feedback: str
    is_approved: bool

    # Tester output
    test_results: str
    tests_passed: bool

    # Debugging and retry management
    retry_count: int
    max_retries: int

    # Final response
    final_response: str
