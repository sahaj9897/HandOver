
from langgraph.graph import StateGraph, START, END

from app.agents.state import AgentState

from app.agents.nodes import (
    planner_node,
    coder_node,
    reviewer_node,
    tester_node,
    debugger_node,
    final_response_node
)


def review_router(state: AgentState):
    """
    Decide whether to proceed, debug, or stop.
    """

    if state["is_approved"]:
        return "tester"

    if state["retry_count"] < state["max_retries"]:
        return "debugger"

    return "final"


def test_router(state: AgentState):
    """
    Actual test execution is not implemented yet.
    Never proceed to Git based on an unexecuted test plan.
    """

    if state["tests_passed"]:
        return "final"

    if state["retry_count"] < state["max_retries"]:
        return "debugger"

    return "final"


def build_graph(checkpointer=None):

    workflow = StateGraph(AgentState)

    # Register agents
    workflow.add_node("planner", planner_node)
    workflow.add_node("coder", coder_node)
    workflow.add_node("reviewer", reviewer_node)
    workflow.add_node("tester", tester_node)
    workflow.add_node("debugger", debugger_node)
    workflow.add_node("final", final_response_node)

    # Main workflow
    workflow.add_edge(START, "planner")
    workflow.add_edge("planner", "coder")
    workflow.add_edge("coder", "reviewer")

    # Review routing
    workflow.add_conditional_edges(
        "reviewer",
        review_router,
        {
            "tester": "tester",
            "debugger": "debugger",
            "final": "final"
        }
    )

    # Testing routing
    workflow.add_conditional_edges(
        "tester",
        test_router,
        {
            "debugger": "debugger",
            "final": "final"
        }
    )

    # Debugging loop
    workflow.add_edge("debugger", "coder")

    workflow.add_edge("final", END)

    return workflow.compile(
        checkpointer=checkpointer
    )
