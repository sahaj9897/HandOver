
from app.agents.graph import build_graph


graph = build_graph()


initial_state = {
    "task": """
    Build a user registration API using FastAPI and PostgreSQL.

    Requirements:
    - Email and password
    - First name and last name
    - Email uniqueness validation
    - Password strength validation
    - Bcrypt password hashing
    - JWT access token
    - Proper error handling
    """,

    "plan": "",

    "code_changes": "",

    "review_feedback": "",

    "is_approved": False,

    "test_results": "",

    "tests_passed": False,

    "retry_count": 0,

    "max_retries": 2,

    "final_response": ""
}


result = graph.invoke(initial_state)


print("\n========== IMPLEMENTATION PLAN ==========\n")
print(result["plan"])

print("\n========== GENERATED CODE ==========\n")
print(result["code_changes"])

print("\n========== REVIEW FEEDBACK ==========\n")
print(result["review_feedback"])

print("\n========== TEST RESULTS ==========\n")
print(result["test_results"])

print("\n========== FINAL RESPONSE ==========\n")
print(result["final_response"])
