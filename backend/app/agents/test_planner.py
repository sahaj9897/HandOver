
from app.agents.graph import build_graph


graph = build_graph()


initial_state = {
    "task": """
    Create a simple Python application.

    Requirements:
    - Create a file named main.py.
    - Print Hello from HandOver Agent.
    - Generate clean and executable Python code.
    """,

    "plan": "",

    "code_changes": "",

    "review_feedback": "",
    "is_approved": False,

    "sandbox_id": None,
    "execution_output": "",
    "execution_exit_code": None,
    "execution_status": "not_started",

    "test_results": "",
    "tests_passed": False,

    "retry_count": 0,
    "max_retries": 2,

    "final_response": ""
}


result = graph.invoke(initial_state)


print("\n========== PLAN ==========\n")
print(result["plan"])

print("\n========== GENERATED CODE ==========\n")
print(result["code_changes"])

print("\n========== REVIEW FEEDBACK ==========\n")
print(result["review_feedback"])

print("\n========== DOCKER EXECUTION ==========\n")
print(result["execution_output"])

print("\n========== TEST RESULTS ==========\n")
print(result["test_results"])

print("\n========== FINAL RESPONSE ==========\n")
print(result["final_response"])
