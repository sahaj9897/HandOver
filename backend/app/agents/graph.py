from langgraph.graph import StateGraph, START, END

from app.agents.state import AgentState

from app.agents.nodes import (
    prepare_workspace_node,
    planner_node,
    coder_node,
    reviewer_node,
    executor_node,
    tester_node,
    debugger_node,
    final_response_node,
)


# --------------------------------------------------
# WORKSPACE ROUTER
# --------------------------------------------------

def workspace_router(state: AgentState):

    if state.get("workspace_status") == "ready":
        return "planner"

    return "final"


# --------------------------------------------------
# REVIEW ROUTER
# --------------------------------------------------

def review_router(state: AgentState):

    if state.get("is_approved", False):
        return "executor"

    if state.get("retry_count", 0) < state.get("max_retries", 2):
        return "debugger"

    return "final"


# --------------------------------------------------
# TEST ROUTER
# --------------------------------------------------

def test_router(state: AgentState):

    # True = passed, None = nothing could be verified. Neither needs a retry.
    if state.get("tests_passed") is not False:
        return "final"

    if state.get("retry_count", 0) < state.get("max_retries", 2):
        return "debugger"

    return "final"


# --------------------------------------------------
# BUILD GRAPH
# --------------------------------------------------

def build_graph(checkpointer=None):

    workflow = StateGraph(AgentState)

    # Infrastructure preparation
    workflow.add_node(
        "prepare_workspace",
        prepare_workspace_node,
    )

    # AI agents
    workflow.add_node("planner", planner_node)
    workflow.add_node("coder", coder_node)
    workflow.add_node("reviewer", reviewer_node)
    workflow.add_node("executor", executor_node)
    workflow.add_node("tester", tester_node)
    workflow.add_node("debugger", debugger_node)
    workflow.add_node("final", final_response_node)

    # Initial flow
    workflow.add_edge(
        START,
        "prepare_workspace",
    )

    workflow.add_conditional_edges(
        "prepare_workspace",
        workspace_router,
        {
            "planner": "planner",
            "final": "final",
        },
    )

    workflow.add_edge("planner", "coder")
    workflow.add_edge("coder", "reviewer")

    # Review decision
    workflow.add_conditional_edges(
        "reviewer",
        review_router,
        {
            "executor": "executor",
            "debugger": "debugger",
            "final": "final",
        },
    )

    # Execution and verification
    workflow.add_edge("executor", "tester")

    workflow.add_conditional_edges(
        "tester",
        test_router,
        {
            "debugger": "debugger",
            "final": "final",
        },
    )

    # Retry loop
    workflow.add_edge("debugger", "coder")

    # Cleanup and finish
    workflow.add_edge("final", END)

    return workflow.compile(
        checkpointer=checkpointer
    )