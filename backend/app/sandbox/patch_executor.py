"""Apply validated code changes to a HandOver sandbox."""

from __future__ import annotations

import base64
import json
import shlex
from typing import Any

from app.sandbox.patch_applier import (
    prepare_changes,
    validate_relative_path,
)


def _inspect_workspace_file(
    manager,
    sandbox_id: str,
    path: str,
) -> str | None:
    """Read a UTF-8 regular file under /workspace, rejecting symlinks."""

    path = validate_relative_path(path)

    script = r"""
import os
import sys
import json
import base64

root = os.path.realpath("/workspace")
relative = sys.argv[1]
target = os.path.join(root, relative)

current = root
for part in relative.split("/"):
    current = os.path.join(current, part)
    if os.path.islink(current):
        print(json.dumps({"error": "Symlink paths are not allowed"}))
        sys.exit(0)

resolved = os.path.realpath(target)

if os.path.commonpath([root, resolved]) != root:
    print(json.dumps({"error": "Path escapes workspace"}))
    sys.exit(0)

if not os.path.exists(target):
    print(json.dumps({"exists": False}))
    sys.exit(0)

if not os.path.isfile(target):
    print(json.dumps({"error": "Target is not a regular file"}))
    sys.exit(0)

try:
    with open(target, "rb") as file:
        content = file.read()

    decoded = content.decode("utf-8")

    print(json.dumps({
        "exists": True,
        "content": base64.b64encode(
            decoded.encode("utf-8")
        ).decode("ascii")
    }))
except UnicodeDecodeError:
    print(json.dumps({"error": "File is not UTF-8 text"}))
"""

    command = (
        "python -c "
        + shlex.quote(script)
        + " "
        + shlex.quote(path)
    )

    result = manager.execute_command(sandbox_id, command)

    if result.get("exit_code") != 0:
        raise RuntimeError(
            f"Could not inspect {path}: {result.get('output', '')}"
        )

    try:
        response = json.loads(result.get("output", ""))
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            f"Invalid workspace inspection response for {path}."
        ) from exc

    if response.get("error"):
        raise ValueError(f"{path}: {response['error']}")

    if not response.get("exists"):
        return None

    try:
        return base64.b64decode(
            response["content"],
            validate=True,
        ).decode("utf-8")
    except (KeyError, ValueError, UnicodeDecodeError) as exc:
        raise RuntimeError(
            f"Invalid file content returned for {path}."
        ) from exc


def _remove_created_file(
    manager,
    sandbox_id: str,
    path: str,
) -> None:
    """Remove a newly created file during rollback."""

    path = validate_relative_path(path)

    script = r"""
import os
import sys

root = os.path.realpath("/workspace")
relative = sys.argv[1]
target = os.path.join(root, relative)

current = root
for part in relative.split("/"):
    current = os.path.join(current, part)
    if os.path.islink(current):
        raise RuntimeError("Symlink detected during rollback")

resolved = os.path.realpath(target)

if os.path.commonpath([root, resolved]) != root:
    raise RuntimeError("Rollback path escapes workspace")

if os.path.isfile(target):
    os.remove(target)
"""

    command = (
        "python -c "
        + shlex.quote(script)
        + " "
        + shlex.quote(path)
    )

    result = manager.execute_command(sandbox_id, command)

    if result.get("exit_code") != 0:
        raise RuntimeError(
            f"Could not remove newly created file {path}: "
            f"{result.get('output', '')}"
        )


def apply_changes_to_workspace(
    manager,
    sandbox_id: str,
    document: dict[str, Any],
) -> list[dict[str, str]]:
    """
    Read originals, validate all changes, then write them.

    If a write fails, restore files already written on a best-effort basis.
    """

    if not sandbox_id:
        raise ValueError("A sandbox ID is required.")

    file_changes = (
        document.get("files")
        if isinstance(document, dict)
        else None
    )

    if not isinstance(file_changes, list) or not file_changes:
        raise ValueError(
            'Coder output must contain a non-empty "files" list.'
        )

    originals: dict[str, str | None] = {}

    # Read every target before writing anything.
    for change in file_changes:
        if not isinstance(change, dict):
            raise ValueError("Each file change must be an object.")

        path = validate_relative_path(change.get("path"))

        if path in originals:
            raise ValueError(f"Duplicate file path: {path}")

        originals[path] = _inspect_workspace_file(
            manager,
            sandbox_id,
            path,
        )

    # Validate the complete change set before the first write.
    prepared = prepare_changes(document, originals)

    written: list[str] = []

    try:
        for item in prepared:
            manager.write_file(
                sandbox_id,
                item["path"],
                item["content"],
            )
            written.append(item["path"])

    except Exception as write_error:
        rollback_errors = []

        for path in reversed(written):
            try:
                original = originals[path]

                if original is None:
                    _remove_created_file(
                        manager,
                        sandbox_id,
                        path,
                    )
                else:
                    manager.write_file(
                        sandbox_id,
                        path,
                        original,
                    )

            except Exception as rollback_error:
                rollback_errors.append(
                    f"{path}: {rollback_error}"
                )

        message = f"Patch application failed: {write_error}"

        if rollback_errors:
            message += (
                "\nRollback also encountered errors:\n"
                + "\n".join(rollback_errors)
            )

        raise RuntimeError(message) from write_error

    return prepared