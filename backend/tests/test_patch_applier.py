import pytest

from app.sandbox.patch_applier import (
    apply_file_change,
    prepare_changes,
    validate_relative_path,
)


def test_create_file():
    result = apply_file_change(
        {
            "path": "src/new.py",
            "operation": "create",
            "content": "print('hi')\n",
        },
        None,
    )

    assert result["status"] == "created"
    assert result["content"] == "print('hi')\n"


def test_patch_file_exact_match():
    result = apply_file_change(
        {
            "path": "src/app.py",
            "operation": "patch",
            "patches": [
                {
                    "old_text": "VALUE = 1",
                    "new_text": "VALUE = 2",
                }
            ],
        },
        "VALUE = 1\n",
    )

    assert result["content"] == "VALUE = 2\n"
    assert result["status"] == "modified"


@pytest.mark.parametrize(
    "path",
    [
        "../secret",
        "/etc/passwd",
        "C:\\temp\\x",
        ".git/config",
        ".env.local",
    ],
)
def test_reject_unsafe_or_protected_paths(path):
    with pytest.raises(ValueError):
        validate_relative_path(path)


def test_reject_missing_patch_target():
    with pytest.raises(ValueError, match="matched 0 times"):
        apply_file_change(
            {
                "path": "src/app.py",
                "operation": "patch",
                "patches": [
                    {
                        "old_text": "MISSING",
                        "new_text": "present",
                    }
                ],
            },
            "VALUE = 1\n",
        )


def test_reject_ambiguous_patch_target():
    with pytest.raises(ValueError, match="matched 2 times"):
        apply_file_change(
            {
                "path": "src/app.py",
                "operation": "patch",
                "patches": [
                    {
                        "old_text": "x",
                        "new_text": "y",
                    }
                ],
            },
            "x + x",
        )


def test_prepare_changes_rejects_duplicate_paths():
    document = {
        "files": [
            {
                "path": "src/a.py",
                "operation": "create",
                "content": "a",
            },
            {
                "path": "src/a.py",
                "operation": "create",
                "content": "b",
            },
        ]
    }

    with pytest.raises(ValueError, match="Duplicate"):
        prepare_changes(
            document,
            {"src/a.py": None},
        )