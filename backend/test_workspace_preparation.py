
from app.agents.nodes import prepare_workspace_node

state = {
    "task": "Inspect this repository",
    "repository_url": "https://github.com/octocat/Hello-World",
    "retry_count": 0,
    "max_retries": 2,
}

result = prepare_workspace_node(state)

print("\nWORKSPACE PREPARATION RESULT")
print("----------------------------")

for key, value in result.items():
    print(f"{key}: {value}")

if result.get("workspace_status") != "ready":
    raise RuntimeError("Workspace preparation failed")

print("\nWORKSPACE PREPARATION PASSED!")

# Clean up this temporary test sandbox.
from app.agents.nodes import get_sandbox_manager

get_sandbox_manager().terminate_sandbox(
    result["sandbox_id"]
)

print("Sandbox cleaned up.")
