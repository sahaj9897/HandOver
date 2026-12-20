import json
import shlex
from pathlib import PurePosixPath
from typing import Any


PYTHON = "$([ -x .venv/bin/python ] && echo .venv/bin/python || echo python)"


def run_in(manager, sandbox_id: str, path: str, command: str, timeout: int = 300):
    """Run a command inside one project folder, with a time limit."""
    return manager.execute_command(
        sandbox_id,
        f"cd {shlex.quote(path)} && "
        f"timeout -k 5 {timeout} sh -c {shlex.quote(command)}",
    )


def check_syntax(manager, sandbox_id: str, changed_files: list[str]) -> str:
    """Check changed files. Returns error text, or '' when all are valid."""
    errors = []

    for path in changed_files:
        name = PurePosixPath(path).name

        if name.endswith(".py"):
            command = f"python -m py_compile {shlex.quote('./' + path)}"
        elif name == "package.json":
            command = f"python -m json.tool {shlex.quote('./' + path)} /dev/null"
        else:
            continue

        result = manager.execute_command(sandbox_id, command)

        if result["exit_code"] != 0:
            errors.append(f"{path}:\n{result['output']}")

    return "\n".join(errors)


def get_test_command(manager, sandbox_id, project: dict[str, Any], files):
    """Find the repository's own test command, or None."""
    path = project.get("directory", ".")

    if project["type"] == "node":
        package = json.loads(
            manager.read_file(sandbox_id, str(PurePosixPath(path, "package.json")))
        )
        script = (package.get("scripts") or {}).get("test", "")

        if script and "no test specified" not in script:
            return "CI=true npm test"

        return None

    if project["type"] == "python":
        prefix = "" if path == "." else f"{path}/"
        has_tests = any(
            f.startswith(prefix)
            and f.endswith(".py")
            and (
                PurePosixPath(f).name.startswith("test")
                or f.endswith("_test.py")
            )
            for f in files
        )

        if not has_tests:
            return None

        if project["framework"] == "django":
            return f"{PYTHON} manage.py test --noinput"

        return (
            f"P={PYTHON}; "
            "$P -m pytest --version >/dev/null 2>&1 || "
            "$P -m pip install -q pytest || exit 1; "
            "$P -m pytest -q --ignore=.venv"
        )

    return None


def run_tests(manager, sandbox_id, applications, files) -> dict[str, dict]:
    """Run every application's tests. Result: {directory: {exit_code, output}}."""
    results = {}

    for project in applications:
        directory = project.get("directory", ".")
        command = get_test_command(manager, sandbox_id, project, files)

        if command is None:
            continue

        result = run_in(manager, sandbox_id, directory, command)

        # pytest exit code 5 means that no tests were collected.
        if project["type"] == "python" and result["exit_code"] == 5:
            continue

        results[directory] = {
            "exit_code": result["exit_code"],
            "output": result["output"][-3000:],
        }

    return results