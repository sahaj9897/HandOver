"""Deterministic, fail-closed patch validation for HandOver.

This module does not access Docker or the filesystem. The caller supplies the
original file contents, then decides when to persist the returned contents.
"""

from __future__ import annotations

import difflib
import re
from pathlib import PurePosixPath
from typing import Any

MAX_FILES = 30
MAX_FILE_BYTES = 200_000
MAX_PATCHES_PER_FILE = 100


def validate_relative_path(raw_path: Any) -> str:
    if not isinstance(raw_path, str):
        raise ValueError("Patch path must be a string.")

    path = raw_path.strip().replace("\\", "/")
    parsed = PurePosixPath(path)

    if (
        not path
        or path.startswith("/")
        or re.match(r"^[A-Za-z]:", path)
        or ".." in parsed.parts
        or not parsed.parts
        or any(part in {"", "."} for part in path.split("/"))
    ):
        raise ValueError(f"Unsafe relative path: {raw_path!r}")

    lowered_parts = [part.lower() for part in parsed.parts]
    filename = lowered_parts[-1]

    if (
        ".git" in lowered_parts
        or filename == ".env"
        or (
            filename.startswith(".env.")
            and filename not in {".env.example", ".env.sample"}
        )
        or filename in {"id_rsa", "id_ed25519"}
        or filename.endswith((".pem", ".p12", ".pfx", ".key"))
    ):
        raise ValueError(f"Protected file cannot be modified: {path}")

    return path


def build_unified_diff(
    path: str,
    original: str,
    updated: str,
) -> str:
    return "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
            n=3,
        )
    )


# Characters that models often write instead of the plain ones.
LOOKALIKES = str.maketrans({
    "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u2010": "-",
    "\u2011": "-", "\u2013": "-", "\u2018": "'", "\u2019": "'",
    "\u201c": '"', "\u201d": '"',
})


def _plain(line: str) -> str:
    return " ".join(line.translate(LOOKALIKES).split())


def _indent(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def replace_similar(text: str, old_text: str, new_text: str) -> str | None:
    """
    Replace whole lines that are the same except for spaces or quote style.
    Only when exactly one place fits. Returns None otherwise.
    """
    old = old_text.strip("\n").split("\n")
    # The "12| " prefix comes from read_file and is not part of the file.
    if all(re.match(r"\s*\d+\| ?", line) for line in old):
        old = [re.sub(r"^\s*\d+\| ?", "", line) for line in old]
        new_text = "\n".join(
            re.sub(r"^\s*\d+\| ?", "", line) for line in new_text.split("\n")
        )

    wanted = [_plain(line) for line in old]
    if not any(wanted):
        return None

    lines = text.split("\n")
    plain = [_plain(line) for line in lines]
    places = [
        i for i in range(len(lines) - len(wanted) + 1)
        if plain[i:i + len(wanted)] == wanted
    ]
    if len(places) != 1:
        return None

    start = places[0]
    found = lines[start:start + len(old)]
    unchanged = {}
    indents = {}
    for written, real in zip(old, found):
        unchanged.setdefault(_plain(written), real)
        if written.strip():
            indents.setdefault(_indent(written), _indent(real))

    result = []
    for line in new_text.strip("\n").split("\n") if new_text.strip() else []:
        if _plain(line) in unchanged and line.strip():
            result.append(unchanged[_plain(line)])
        elif _indent(line) in indents:
            result.append(indents[_indent(line)] + line.lstrip())
        else:
            result.append(line)

    return "\n".join(lines[:start] + result + lines[start + len(old):])


def apply_file_change(
    change: dict[str, Any],
    original: str | None,
) -> dict[str, str]:
    """Validate and calculate one create/patch file operation."""

    if not isinstance(change, dict):
        raise ValueError("Each file change must be an object.")

    path = validate_relative_path(change.get("path"))
    operation = change.get("operation")

    if operation == "create":
        if original is not None:
            raise ValueError(f"Cannot create {path}: file already exists.")

        updated = change.get("content")

        if not isinstance(updated, str):
            raise ValueError(
                f"Create operation for {path} needs string content."
            )

        original_for_diff = ""

    elif operation == "patch":
        if not isinstance(original, str):
            raise ValueError(
                f"Cannot patch {path}: original file does not exist."
            )

        patches = change.get("patches")

        if not isinstance(patches, list) or not patches:
            raise ValueError(
                f"Patch operation for {path} needs a non-empty patches list."
            )

        if len(patches) > MAX_PATCHES_PER_FILE:
            raise ValueError(f"Too many patch operations for {path}.")

        # Windows files use CRLF, but the model always writes LF.
        # Match on LF, then write the file's own line endings back.
        crlf = "\r\n" in original and (
            original.count("\r\n") == original.count("\n")
        )
        updated = original.replace("\r\n", "\n") if crlf else original

        for index, item in enumerate(patches, start=1):
            if not isinstance(item, dict):
                raise ValueError(
                    f"Patch {index} for {path} must be an object."
                )

            old_text = item.get("old_text")
            new_text = item.get("new_text")

            if not isinstance(old_text, str) or not old_text:
                raise ValueError(
                    f"Patch {index} for {path} needs non-empty old_text."
                )

            if not isinstance(new_text, str):
                raise ValueError(
                    f"Patch {index} for {path} needs string new_text."
                )

            if crlf:
                old_text = old_text.replace("\r\n", "\n")
                new_text = new_text.replace("\r\n", "\n")

            occurrences = updated.count(old_text)

            if occurrences == 0:
                similar = replace_similar(updated, old_text, new_text)
                if similar is not None:
                    updated = similar
                    continue

            if occurrences != 1:
                raise ValueError(
                    f"Patch {index} for {path} is ambiguous or stale: "
                    f"old_text matched {occurrences} times; "
                    "expected exactly once."
                )

            updated = updated.replace(old_text, new_text, 1)

        if crlf:
            updated = updated.replace("\n", "\r\n")

        original_for_diff = original

    else:
        raise ValueError(
            f"Unsupported operation for {path}: {operation!r}."
        )

    if len(updated.encode("utf-8")) > MAX_FILE_BYTES:
        raise ValueError(f"Updated file is too large: {path}.")

    return {
        "path": path,
        "content": updated,
        "diff": build_unified_diff(
            path,
            original_for_diff,
            updated,
        ),
        "status": "created" if operation == "create" else "modified",
    }


def prepare_changes(
    document: dict[str, Any],
    originals: dict[str, str | None],
) -> list[dict[str, str]]:
    """Validate the whole change set before the caller writes any file."""

    if (
        not isinstance(document, dict)
        or not isinstance(document.get("files"), list)
    ):
        raise ValueError(
            'Coder output must be an object with a "files" list.'
        )

    changes = document["files"]

    if not changes or len(changes) > MAX_FILES:
        raise ValueError(
            f"File change count must be between 1 and {MAX_FILES}."
        )

    seen: set[str] = set()
    prepared = []

    for change in changes:
        if not isinstance(change, dict):
            raise ValueError("Each file change must be an object.")

        path = validate_relative_path(change.get("path"))

        if path in seen:
            raise ValueError(
                f"Duplicate file path in one change set: {path}."
            )

        seen.add(path)

        prepared.append(
            apply_file_change(
                change,
                originals.get(path),
            )
        )

    return prepared
