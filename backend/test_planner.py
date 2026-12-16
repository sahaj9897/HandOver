
from app.agents.nodes import (
    prepare_workspace_node,
    planner_node,
    get_sandbox_manager,
)

state = {
    "task": "Explain the structure of this repository and identify how its README can be improved.",
    "repository_url": "https://github.com/octocat/Hello-World",
    "retry_count": 0,
    "max_retries": 2,
}

try:
    # Step 1: Prepare workspace and clone repository.
    prepared = prepare_workspace_node(state)
    state.update(prepared)

    if state.get("workspace_status") != "ready":
        raise RuntimeError(state.get("execution_output", "Workspace preparation failed"))

    print("Repository cloned successfully.")

    # Step 2: Planner inspects actual repository files.
    planned = planner_node(state)
    state.update(planned)

    print("\nREPOSITORY CONTEXT:")
    print(state["repository_context"][:4000])

    print("\nPLANNER OUTPUT:")
    print(state["plan"])

    if not state.get("plan"):
        raise RuntimeError("Planner did not generate a plan.")

    print("\nPLANNER TEST PASSED!")

finally:
    # Step 3: Clean up Docker resources.
    sandbox_id = state.get("sandbox_id")

    if sandbox_id:
        get_sandbox_manager().terminate_sandbox(sandbox_id)
        print("Sandbox cleaned up.")
