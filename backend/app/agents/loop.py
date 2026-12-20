"""The agent loop: the model calls tools until it calls its finish tool."""

import json
import re
from dataclasses import dataclass
from typing import Any, Callable

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from app.agents.llm import InvalidToolCall, RequestTooLarge, call_model
from app.agents.toolcalls import match_arguments, match_name, rescue
from app.core.config import settings

REMOVED = "[Old output removed to save space. Call the tool again if needed.]"


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    run: Callable[..., str]
    required: tuple[str, ...] = ()
    # Understood when the model uses it, but not offered.
    hidden: bool = False

    def schema(self):
        # Models often send null for a value they leave out. Allow it, or
        # the provider refuses the whole answer.
        properties = {
            name: spec if name in self.required or "enum" in spec
            else {**spec, "type": [spec["type"], "null"]}
            for name, spec in self.parameters.items()
        }
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": list(self.required),
                },
            },
        }


class FinishRejected(ValueError):
    """Raised by a finish tool when the work is not ready yet."""


def _size(message) -> int:
    size = len(str(message.content))
    for call in getattr(message, "tool_calls", None) or []:
        size += len(json.dumps(call["args"], default=str))
    return size


def compact(messages, budget: int):
    """Return a copy that fits the budget. The oldest output goes first."""

    messages = list(messages)

    def too_big():
        return sum(map(_size, messages)) > budget

    for index in range(2, max(2, len(messages) - 2)):
        if not too_big():
            return messages

        message = messages[index]

        if isinstance(message, ToolMessage) and len(message.content) > 200:
            messages[index] = message.model_copy(update={"content": REMOVED})

        elif isinstance(message, AIMessage) and message.tool_calls:
            calls = [
                {
                    **call,
                    "args": {
                        key: value[:80] + "..."
                        if isinstance(value, str) and len(value) > 120
                        else value
                        for key, value in call["args"].items()
                    },
                }
                for call in message.tool_calls
            ]
            messages[index] = AIMessage(content="", tool_calls=calls)

    # Still too big: shorten what is left, longest first.
    for _ in range(8):
        if not too_big():
            break

        index = max(
            range(1, len(messages)),
            key=lambda i: len(str(messages[i].content)),
        )
        content = str(messages[index].content)

        if len(content) < 1000:
            break

        keep = len(content) // 3
        messages[index] = messages[index].model_copy(update={
            "content": content[:keep] + "\n[...shortened...]\n" + content[-keep:]
        })

    return messages


def token_limit(error: str) -> int | None:
    """Groq writes the limit in its error: "Limit 8000, Requested 9200"."""
    found = re.search(r"Limit:? (\d+)", error)
    return int(found.group(1)) if found else None


def run_loop(llm, system, user, tools, finish, max_steps, emit, agent):
    """
    Run one agent. Returns the result of a finish tool, or None when it used
    all its steps. "finish" is one tool or a list. The first is the normal one.

    Nothing the model clearly meant is thrown away: a call with other names,
    or one that the provider refused, is repaired and run.
    """

    finishes = finish if isinstance(finish, list) else [finish]
    main = finishes[0]
    by_name = {tool.name: tool for tool in [*tools, *finishes]}
    ends = {tool.name for tool in finishes}
    edit_names = {"edit_file", "create_file", "delete_file", "apply_patch"}
    editing = "edit_file" in by_name

    # The model always sees all its tools. Taking some away makes Groq
    # refuse the call that the model wants to make.
    schemas = [tool.schema() for tool in by_name.values() if not tool.hidden]
    model = llm.bind_tools(schemas)

    overhead = len(system) + len(json.dumps(schemas))
    budget = settings.AGENT_CONTEXT_CHARS
    messages = [SystemMessage(system), HumanMessage(user)]
    seen: dict[str, int] = {}
    step, unusable, edits = 0, 0, 0

    def problem(text):
        emit("agent_problem", f"{agent}: {text}"[:500], {"agent": agent})

    # Two extra steps to finish, for a model that is still busy at the end.
    while step < max_steps + 2 and unusable < 6:

        try:
            response = call_model(model, compact(messages, budget), emit)

        except RequestTooLarge as exc:
            unusable += 1
            limit = token_limit(str(exc))
            # About 3.2 characters per token for code.
            fits = int(
                (limit - settings.LLM_MAX_TOKENS) * 3.2 - overhead
            ) if limit else budget
            budget = min(int(budget * 0.75), max(fits, 3000))
            if budget < 2500:
                raise
            continue

        except InvalidToolCall as exc:
            response = rescue(exc.generation, by_name)

            if response is None:
                unusable += 1
                problem(f"the model's tool call could not be read. {exc}")
                messages.append(HumanMessage(
                    "Your last tool call could not be read. Use one of these "
                    "tools: " + ", ".join(t["function"]["name"] for t in schemas)
                ))
                continue

        # Arguments that were almost JSON.
        broken = getattr(response, "invalid_tool_calls", None) or []
        if broken and not response.tool_calls:
            response = rescue(
                {"name": broken[0]["name"], "arguments": broken[0]["args"]},
                by_name,
            ) or AIMessage("")

        if not response.tool_calls:
            # Some models write the call as text.
            response = rescue(str(response.content), by_name) or response

        if not response.tool_calls:
            unusable += 1
            reason = (getattr(response, "response_metadata", None) or {}).get(
                "finish_reason"
            )
            problem(
                "the answer was cut off at LLM_MAX_TOKENS."
                if reason == "length" else "the model did not call a tool."
            )
            messages += [
                AIMessage(str(response.content)[:500] or "..."),
                HumanMessage(
                    "Answer with one tool call, and think briefly. When the "
                    f"work is done, call {main.name}."
                ),
            ]
            continue

        step += 1
        unusable = 0
        calls, outputs, result = [], [], None

        for call in response.tool_calls:
            name = match_name(call["name"], by_name)
            tool = by_name.get(name)
            args, unknown = match_arguments(
                call["args"] or {},
                tool.schema()["function"]["parameters"] if tool else {},
            )
            # History shows the correct form, so the model learns it.
            calls.append({
                "name": name or call["name"], "args": args, "id": call["id"],
            })
            key = f"{name}{json.dumps(args, sort_keys=True, default=str)}"
            seen[key] = seen.get(key, 0) + 1

            if tool and name not in ends:
                emit(
                    "agent_step",
                    f"{agent}: {name} {describe(args)}".strip(),
                    {"agent": agent, "tool": name},
                )

            try:
                missing = [
                    item for item in (tool.required if tool else ())
                    if item not in args
                ]
                if tool is None:
                    output = f"Error: there is no tool named {call['name']}."
                elif missing:
                    output = f"Error: {name} also needs {', '.join(missing)}."
                elif name in ends:
                    result = tool.run(**args)
                    output = "Done."
                else:
                    output = str(tool.run(**args)) or "(no output)"
                    if name in edit_names:
                        edits += not output.startswith("Error")

            except FinishRejected as exc:
                output = f"Not finished yet: {exc}"

            except Exception as exc:
                # A tool error is information for the model, not a crash.
                output = f"Error: {exc}"

            if output.startswith(("Error", "Not finished")):
                problem(f"{name or call['name']}: {output}")

            hints = []
            if unknown:
                hints.append(
                    f"{name} has no {', '.join(unknown)}. It takes "
                    + ", ".join(tool.parameters) + "."
                    if tool else ""
                )
            if seen[key] > 1 and name not in ends and name != "run_command":
                hints.append(
                    f"You made this exact call {seen[key]} times. Do "
                    "something different now."
                )
            if editing and not edits and step >= 3 and name not in ends:
                hints.append(
                    "Nothing is edited yet. If you have seen the code, call "
                    "edit_file now."
                )
            if step >= max_steps - 1 and name not in ends:
                hints.append(f"You are almost out of steps. Call {main.name}.")

            outputs.append(ToolMessage(
                "\n".join([output, *(f"[{hint}]" for hint in hints if hint)]),
                tool_call_id=call["id"],
            ))

        messages += [AIMessage("", tool_calls=calls), *outputs]

        if result is not None:
            return result

    return None


def describe(args) -> str:
    if args.get("path"):
        lines = [str(args[k]) for k in ("line_start", "line_end") if args.get(k)]
        return str(args["path"])[:120] + (f" lines {'-'.join(lines)}" if lines else "")
    for key in ("query", "command", "name"):
        if args.get(key):
            return str(args[key]).replace("\n", " ")[:120]
    return ""
