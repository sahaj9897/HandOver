"""
Understand tool calls the way models really write them.

Models are trained on other tools, so they use other names for the same thing:
"repo_browser.open_file" with "line_start" instead of "read_file" with
"start_line". Groq refuses a call that does not match exactly, but its error
contains the whole call. This module repairs such calls.
"""

import json
import re
import uuid

from langchain_core.messages import AIMessage

TOOL_NAMES = {
    "read_file": "open_file open read cat view view_file get_file show_file",
    "search_code": "search grep find rg find_in_files search_files",
    "list_files": "print_tree tree ls list list_dir list_directory",
    "edit_file": "edit replace str_replace replace_in_file update_file "
                 "modify_file replace_text",
    "create_file": "create write_file write new_file add_file",
    "delete_file": "delete remove remove_file rm",
    "run_command": "exec shell bash run execute terminal run_shell",
    "apply_patch": "patch apply_diff",
    "finish_work": "finish done complete",
    "submit_plan": "plan finish_plan finish done",
    "submit_review": "review finish_review finish done",
    "finish_testing": "finish done submit_tests",
    "submit_diagnosis": "diagnosis finish done",
}

ARGUMENT_NAMES = {
    "path": "file file_path filepath filename file_name target_file",
    "line_start": "start_line start from from_line begin first_line offset",
    "line_end": "end_line end to to_line last_line",
    "line": "line_number at_line lineno",
    "query": "pattern text q search search_term term keyword regex",
    "old_text": "old old_string old_str search find original before target",
    "new_text": "new new_string new_str replace replacement updated after",
    "content": "contents text body file_content code new_text",
    "command": "cmd script",
    "directory": "workdir cwd dir working_directory",
    "patch": "diff input content text",
    "summary": "message text result description",
    "reason": "message why explanation text",
    "plan": "steps summary text description",
    "cause": "root_cause problem",
    "instructions": "fix solution steps",
    "app": "application service",
    "expect_status": "status expected_status status_code",
    "expect_text": "expected_text contains expected",
}


def _known(text):
    return text.split()


def match_name(name, available):
    """The tool the model meant, or None."""
    if name in available:
        return name

    # "repo_browser.open_file", "functions.read_file<|channel|>commentary"
    short = re.split(r"[.:/]", re.split(r"<\|", str(name))[0])[-1].strip()
    short = re.sub(r"[-\s]+", "_", short).lower()

    if short in available:
        return short

    return next(
        (
            ours for ours in available
            if short in _known(TOOL_NAMES.get(ours, ""))
        ),
        None,
    )


def match_arguments(args, schema):
    """Rename, convert and drop arguments. Returns (args, unknown names)."""
    properties = schema.get("properties", {})
    result, unknown = {}, []

    for key, value in args.items():
        if key in properties:
            result[key] = value

    for key, value in args.items():
        if key in properties:
            continue
        ours = next(
            (
                name for name in properties
                if name not in result
                and key.lower() in _known(ARGUMENT_NAMES.get(name, ""))
            ),
            None,
        )
        if ours:
            result[ours] = value
        else:
            unknown.append(key)

    for key, value in list(result.items()):
        kind = properties[key].get("type")
        kinds = kind if isinstance(kind, list) else [kind]

        if value is None:
            del result[key]
        elif "integer" in kinds:
            number = re.search(r"-?\d+", str(value))
            if number:
                result[key] = int(number.group())
            else:
                del result[key]
        elif "string" in kinds and not isinstance(value, str):
            if key == "command" and isinstance(value, list):
                # ["bash", "-lc", "npm test"]
                shell = len(value) == 3 and str(value[1]).startswith("-")
                value = value[2] if shell else " ".join(map(str, value))
            elif isinstance(value, list) and all(
                isinstance(item, str) for item in value
            ):
                value = "\n".join(value)
            result[key] = value if isinstance(value, str) else json.dumps(value)
        elif "array" in kinds and not isinstance(value, list):
            result[key] = [value]

    return result, unknown


def _load(text):
    """Read JSON, also when the model left something around it."""
    try:
        return json.loads(text, strict=False)
    except (ValueError, TypeError):
        pass
    start, end = str(text).find("{"), str(text).rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1], strict=False)
    except ValueError:
        return None


def rescue(generation, available):
    """Turn a refused call into a normal answer. None if it is unreadable."""
    data = generation if isinstance(generation, dict) else _load(generation)
    name, args = None, None

    if isinstance(data, list) and data:
        data = data[0]

    if isinstance(data, dict):
        function = data.get("function")
        if isinstance(function, dict):
            data = function
        if isinstance(data.get("name"), str):
            name = data["name"]
            args = data.get("arguments", data.get("parameters", {}))
            if isinstance(args, str):
                args = _load(args)
        else:
            args = data

    if name is None:
        # "... to=functions.read_file <|message|>{...}"
        found = re.search(r"(?:to=|<function=)([\w.]+)", str(generation))
        name = found.group(1) if found else None

    ours = match_name(name, available) if name else None

    if ours is None or not isinstance(args, dict):
        return None

    return AIMessage("", tool_calls=[
        {"name": ours, "args": args, "id": f"call_{uuid.uuid4().hex[:12]}"}
    ])


def parse_place(value):
    """"src/a.js:10-20", {"path": ..., "line_start": 10} -> one place."""
    if isinstance(value, dict):
        place, _ = match_arguments(value, {"properties": {
            "path": {"type": "string"},
            "line_start": {"type": "integer"},
            "line_end": {"type": "integer"},
            "line": {"type": "integer"},
        }})
        if "line" in place:
            place.setdefault("line_start", place.pop("line"))
        return place if place.get("path") else None

    found = re.match(
        r"\s*`?([^\s:`(]+)`?(?:\D*?(\d+))?(?:\s*(?:-|\u2013|to|,)\s*(\d+))?",
        str(value),
    )
    if not found:
        return None
    place = {"path": found.group(1)}
    if found.group(2):
        place["line_start"] = int(found.group(2))
        place["line_end"] = int(found.group(3) or found.group(2))
    return place
