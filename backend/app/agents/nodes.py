
import os

from langchain.chat_models import init_chat_model

from app.core.config import settings

from app.agents.state import AgentState

from app.agents.prompts import (
    PLANNER_PROMPT,
    CODER_PROMPT,
    REVIEWER_PROMPT,
    TESTER_PROMPT,
    DEBUGGER_PROMPT
)


# --------------------------------
# LLM FACTORY
# --------------------------------

def get_llm():
    """
    Initialize the LLM based on environment configuration.
    """

    provider = settings.LLM_PROVIDER.lower()

    api_keys = {
        "groq": settings.GROQ_API_KEY,
        "openai": settings.OPENAI_API_KEY,
        "google_genai": settings.GOOGLE_API_KEY,
        "anthropic": settings.ANTHROPIC_API_KEY
    }

    api_key = api_keys.get(provider)

    if not api_key:
        raise ValueError(
            f"API key for provider '{provider}' is missing"
        )

    env_names = {
        "groq": "GROQ_API_KEY",
        "openai": "OPENAI_API_KEY",
        "google_genai": "GOOGLE_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY"
    }

    os.environ[env_names[provider]] = api_key

    return init_chat_model(
        model=settings.LLM_MODEL,
        model_provider=provider,
        temperature=settings.LLM_TEMPERATURE
    )


# --------------------------------
# PLANNER AGENT
# --------------------------------

def planner_node(state: AgentState):

    llm = get_llm()

    response = llm.invoke([
        ("system", PLANNER_PROMPT),
        ("human", state["task"])
    ])

    return {
        "plan": response.content
    }


# --------------------------------
# CODER AGENT
# --------------------------------

def coder_node(state: AgentState):

    llm = get_llm()

    response = llm.invoke([
        ("system", CODER_PROMPT),
        (
            "human",
            f"""
            USER TASK:
            {state['task']}

            IMPLEMENTATION PLAN:
            {state['plan']}

            PREVIOUS CODE:
            {state['code_changes']}

            REVIEW FEEDBACK:
            {state['review_feedback']}

            TEST RESULTS:
            {state['test_results']}
            """
        )
    ])

    return {
        "code_changes": response.content,
        "review_feedback": "",
        "is_approved": False
    }


# --------------------------------
# REVIEWER AGENT
# --------------------------------


def reviewer_node(state: AgentState):

    llm = get_llm()

    # Limit input size to reduce token consumption
    code = state["code_changes"][:10000]
    plan = state["plan"][:3000]
    task = state["task"][:2000]

    response = llm.invoke([
        ("system", REVIEWER_PROMPT),
        (
            "human",
            f"""
            TASK:
            {task}

            PLAN:
            {plan}

            CODE:
            {code}

            Review the implementation and return
            APPROVED or REJECTED with concise feedback.
            """
        )
    ])

    feedback = response.content

    approved = (
        "VERDICT: APPROVED" in feedback.upper()
        and "VERDICT: REJECTED" not in feedback.upper()
    )

    return {
        "review_feedback": feedback,
        "is_approved": approved
    }

# --------------------------------
# TESTER AGENT
# --------------------------------

def tester_node(state: AgentState):

    llm = get_llm()

    response = llm.invoke([
        ("system", TESTER_PROMPT),
        (
            "human",
            f"""
            ORIGINAL TASK:
            {state['task']}

            GENERATED CODE:
            {state['code_changes']}

            REVIEW FEEDBACK:
            {state['review_feedback']}
            """
        )
    ])

    return {
        "test_results": response.content,
        "tests_passed": False
    }


# --------------------------------
# DEBUGGER AGENT
# --------------------------------

def debugger_node(state: AgentState):

    llm = get_llm()

    response = llm.invoke([
        ("system", DEBUGGER_PROMPT),
        (
            "human",
            f"""
            ORIGINAL TASK:
            {state['task']}

            GENERATED CODE:
            {state['code_changes']}

            REVIEW FEEDBACK:
            {state['review_feedback']}

            TEST RESULTS:
            {state['test_results']}
            """
        )
    ])

    return {
        "review_feedback": response.content,
        "retry_count": state["retry_count"] + 1
    }


# --------------------------------
# FINAL RESPONSE
# --------------------------------

def final_response_node(state: AgentState):

    if state["tests_passed"] and state["is_approved"]:
        message = "Implementation reviewed and tests passed."

    elif state["is_approved"]:
        message = (
            "Code review approved. Tests have not been executed. "
            "Sandbox integration is required before verification."
        )

    else:
        message = (
            "Implementation could not be approved. "
            "Review the feedback before proceeding."
        )

    return {
        "final_response": message
    }
