import json

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.agents.loop import FinishRejected, Tool, compact, run_loop
from app.agents.verification import (
    compare_with_baseline,
    judge,
    make_check,
    task_is_proven,
)
from app.integration.github.client import GitHubAPIError
from app.integration.github.publisher import GitHubPublisher
from app.sandbox.patch_applier import apply_file_change
from app.sandbox.project_detector import detect_project


def test_frontend_and_backend_keep_their_own_folders():
    apps = detect_project([
        "client/package.json", "client/package-lock.json",
        "client/src/App.js", "server/package.json",
    ])["applications"]
    assert [(a["directory"], a["lockfile"]) for a in apps] == [
        ("client", "package-lock.json"), ("server", None),
    ]


def test_patch_keeps_windows_line_endings():
    result = apply_file_change({
        "path": "a.js", "operation": "patch",
        "patches": [{"old_text": "a();\nb();", "new_text": "a();\nc();"}],
    }, "a();\r\nb();\r\n")
    assert result["content"] == "a();\r\nc();\r\n"


# ---------------- judge ----------------

PASSED = make_check("Repository tests in .", "tests", "passed")


def test_judge_needs_evidence():
    assert judge([PASSED])[0] == "verified"
    assert judge([make_check("t", "tests", "skipped")])[0] == "incomplete"
    assert judge([PASSED, make_check("x", "api", "failed")])[0] == "failed"
    assert judge([PASSED, make_check("x", "api", "incomplete")])[0] == "incomplete"
    assert judge([PASSED], {"status": "rejected"})[0] == "incomplete"


def test_old_tests_are_not_proof_of_the_task():
    assert not task_is_proven([PASSED], ["src/a.js"], {})
    assert task_is_proven([PASSED], ["src/a.test.js"], {})
    assert task_is_proven([PASSED], ["tests/test_a.py"], {})
    assert task_is_proven([PASSED], ["a.js"], {".": {"exit_code": 1}})
    assert not task_is_proven([PASSED], ["src/latest.js", "contest.py"], {})


def test_only_new_page_problems_are_blamed_on_the_change():
    def page(*problems):
        return [make_check("Home page", "browser", "failed", problems=list(problems))]

    same, new = page("old"), page("old", "new")
    compare_with_baseline(same, page("old"))
    compare_with_baseline(new, page("old"))
    assert same[0]["status"] == "preexisting"
    assert new[0]["status"] == "failed" and "new" in new[0]["detail"]


# ---------------- loop ----------------

class FakeModel:
    def __init__(self, *answers):
        self.answers = list(answers)

    def bind_tools(self, *_, **__):
        return self

    def invoke(self, messages):
        self.messages = messages
        return self.answers.pop(0)


def says(name, **args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": name}])


def run(model, finish=lambda **a: a, steps=5):
    return run_loop(
        model, "s", "u",
        [Tool("look", "", {}, lambda **_: 1 / 0)],
        Tool("finish", "", {"ok": {"type": "integer"}}, finish), steps, lambda *a: None, "Test",
    )


def test_loop_survives_tool_errors_and_chat():
    model = FakeModel(AIMessage("hello"), says("look"), says("nope"),
                      says("finish", ok=1))
    assert run(model) == {"ok": 1}


def test_finish_can_be_refused():
    answers = iter([FinishRejected("not yet"), None])

    def finish(**_):
        error = next(answers)
        if error:
            raise error
        return {"done": 1}

    assert run(FakeModel(says("finish"), says("finish")), finish) == {"done": 1}


def test_loop_stops_at_its_step_limit():
    assert run(FakeModel(*[says("look")] * 5), steps=3) is None
    # Answers without a tool call have their own limit.
    assert run(FakeModel(*[AIMessage("hm")] * 8), steps=3) is None


def test_compact_fits_and_keeps_tool_pairs():
    messages = [SystemMessage("s"), HumanMessage("task")]
    for i in range(10):
        messages += [
            AIMessage("", tool_calls=[
                {"name": "t", "args": {"x": "y" * 900}, "id": str(i)}]),
            ToolMessage("z" * 3000, tool_call_id=str(i)),
        ]
    small = compact(messages, 12000)
    assert len(small) == len(messages)
    assert small[1].content == "task" and small[-1].content == "z" * 3000
    assert sum(len(str(m.content)) for m in small) <= 12000
    assert [m.tool_call_id for m in small if isinstance(m, ToolMessage)] == [
        str(i) for i in range(10)]


# ---------------- publisher ----------------

def test_publisher_only_writes_its_own_branches():
    with pytest.raises(ValueError):
        GitHubPublisher("t", "o", "r").publish("b", "main", "main", [], "t", "")


def test_publisher_explains_missing_permissions():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(403, content=json.dumps({"message": "no"}))
    )
    with pytest.raises(GitHubAPIError, match="Contents: Read and write"):
        GitHubPublisher("t", "o", "r", transport).publish(
            "b", "main", "handover/x", [], "t", "")


# ---------------- fixes from the first real Groq run ----------------

def edit(text, old, new):
    return apply_file_change({
        "path": "a.jsx", "operation": "patch",
        "patches": [{"old_text": old, "new_text": new}],
    }, text)["content"]


def test_edit_accepts_different_spaces_and_keeps_the_files_own():
    text = "<div>\r\n      <h2>\r\n        Sign In\r\n      </h2>\r\n</div>\r\n"
    assert edit(text, "<h2>\n  Sign In\n</h2>", "<h2>\n  Welcome\n</h2>") == (
        text.replace("Sign In", "Welcome"))


def test_edit_accepts_line_numbers_and_typographic_characters():
    assert edit("  a('x-y');\n", "7|   a(\u2018x\u2011y\u2019);", "7|   b();") == "  b();\n"


def test_similar_text_in_two_places_is_still_refused():
    with pytest.raises(ValueError, match="matched 0 times"):
        edit("  go( 1);\n    go( 1);\n", "go(  1);", "stop();")


def test_mixed_line_endings():
    assert edit("a\r\nb\nc\r\n", "b", "x") == "a\r\nx\nc\r\n"


def test_optional_arguments_may_be_null():
    tool = Tool("t", "", {"a": {"type": "string"}, "b": {"type": "integer"}},
                print, ("a",))
    properties = tool.schema()["function"]["parameters"]["properties"]
    assert properties["a"]["type"] == "string"
    assert properties["b"]["type"] == ["integer", "null"]


def test_refused_calls_do_not_use_up_steps():
    model = FakeModel(*[AIMessage("thinking...")] * 4, says("look"),
                      says("finish", ok=1))
    assert run(model, steps=3) == {"ok": 1}


# ---------------- fixes from the second real Groq run ----------------

from app.agents.toolcalls import match_arguments, match_name, parse_place, rescue
from app.agents.tools import Workspace

READ = {"properties": {
    "path": {"type": "string"},
    "line_start": {"type": ["integer", "null"]},
    "line_end": {"type": ["integer", "null"]},
}}


def test_refused_call_from_groq_is_used():
    # Copied from a real error message.
    generation = (
        '{"name": "repo_browser.open_file", "arguments": '
        '{"path":"LMS/src/pages/Login.jsx","line_start":240,"line_end":270}}'
    )
    call = rescue(generation, {"read_file", "edit_file"}).tool_calls[0]
    assert call["name"] == "read_file"
    assert call["args"]["line_start"] == 240
    assert rescue("no call here", {"read_file"}) is None
    assert rescue('{"name": "launch_rocket", "arguments": {}}', {"read_file"}) is None


def test_other_names_and_types_are_understood():
    assert match_name("functions.search", {"search_code", "read_file"}) == "search_code"
    assert match_name("read_file<|channel|>commentary", {"read_file"}) == "read_file"
    args, unknown = match_arguments(
        {"file_path": "a.js", "start_line": "5", "end": 9, "color": "red"}, READ)
    assert args == {"path": "a.js", "line_start": 5, "line_end": 9}
    assert unknown == ["color"]


def test_places_in_any_form():
    assert parse_place("src/a.js") == {"path": "src/a.js"}
    assert parse_place("src/a.js:10-20") == {
        "path": "src/a.js", "line_start": 10, "line_end": 20}
    assert parse_place("src/a.js (line 7)") == {
        "path": "src/a.js", "line_start": 7, "line_end": 7}
    assert parse_place({"file": "a.js", "start_line": 3})["line_start"] == 3


def test_repeated_text_uses_the_named_line():
    space = Workspace.__new__(Workspace)
    space.targets = {"a": {256}}
    rows = [256, 259, 260]
    assert space._choose_row("a", rows, 256) == 256
    assert space._choose_row("a", rows, 261) == 260
    assert space._choose_row("a", rows, None) == 256
    assert space._choose_row("b", rows, None) is None
    assert space._choose_row("a", rows, 20) is None
    text = "\n".join(["x", "Sign In", "y", "Sign In", "y"])
    old, new = Workspace._widen(text, "Sign In", "Hi", 4)
    assert text.count(old) == 1
    assert text.replace(old, new) == "x\nSign In\ny\nHi\ny"
