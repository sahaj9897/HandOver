from langgraph.graph import END, START, StateGraph

from app.agents.nodes import (
    coder_node,
    debugger_node,
    final_response_node,
    planner_node,
    prepare_workspace_node,
    reviewer_node,
    setup_project_node,
    verify_node,
)
from app.agents.state import AgentState
from app.core.config import settings


def after_workspace(state: AgentState):
    return "planner" if state["workspace_status"] == "ready" else "final"


def after_planner(state: AgentState):
    return "final" if state["mode"] == "blocked" else "setup_project"


def after_setup(state: AgentState):
    return "coder" if state["mode"] == "change" else "verify"


def after_coder(state: AgentState):
    return "reviewer" if state["has_changes"] else "final"


def after_review(state: AgentState):
    rejected = state["review"]["status"] == "rejected"
    # The Coder gets one chance to answer the review. After that the change is
    # still tested, and the user sees the open objections and decides.
    return "coder" if rejected and state["review_round"] < 2 else "verify"


def after_verify(state: AgentState):
    if (
        state["mode"] == "change"
        and state["verification_status"] == "failed"
        and state.get("retry_count", 0) < settings.AGENT_MAX_RETRIES
    ):
        return "debugger"
    return "final"


def after_debugger(state: AgentState):
    return "coder" if state["feedback"] else "verify"


def build_graph(checkpointer=None):
    graph = StateGraph(AgentState)

    graph.add_node("prepare_workspace", prepare_workspace_node)
    graph.add_node("planner", planner_node)
    graph.add_node("setup_project", setup_project_node)
    graph.add_node("coder", coder_node)
    graph.add_node("reviewer", reviewer_node)
    graph.add_node("verify", verify_node)
    graph.add_node("debugger", debugger_node)
    graph.add_node("final", final_response_node)

    graph.add_edge(START, "prepare_workspace")
    graph.add_conditional_edges(
        "prepare_workspace", after_workspace, ["planner", "final"]
    )
    graph.add_conditional_edges(
        "planner", after_planner, ["setup_project", "final"]
    )
    graph.add_conditional_edges(
        "setup_project", after_setup, ["coder", "verify"]
    )
    graph.add_conditional_edges("coder", after_coder, ["reviewer", "final"])
    graph.add_conditional_edges("reviewer", after_review, ["coder", "verify"])
    graph.add_conditional_edges("verify", after_verify, ["debugger", "final"])
    graph.add_conditional_edges("debugger", after_debugger, ["coder", "verify"])
    graph.add_edge("final", END)

    return graph.compile(checkpointer=checkpointer)
