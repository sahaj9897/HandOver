import base64
import json
import shlex

import pytest

from app.sandbox.patch_executor import apply_changes_to_workspace


class FakeManager:
    def __init__(self, files=None, fail_write_at=None):
        self.files = dict(files or {})
        self.write_count = 0
        self.fail_write_at = fail_write_at

    def execute_command(self, sandbox_id, command):
        parts = shlex.split(command)
        script = parts[2]
        path = parts[3]

        if '"exists": False' in script or '"exists": True' in script:
            if path not in self.files:
                output = json.dumps({"exists": False})
            else:
                encoded = base64.b64encode(
                    self.files[path].encode("utf-8")
                ).decode("ascii")

                output = json.dumps({
                    "exists": True,
                    "content": encoded,
                })

            return {
                "exit_code": 0,
                "output": output,
            }

        if "os.remove(target)" in script:
            self.files.pop(path, None)
            return {
                "exit_code": 0,
                "output": "",
            }

        return {
            "exit_code": 1,
            "output": "Unknown fake command",
        }

    def write_file(self, sandbox_id, path, content):
        self.write_count += 1

        if self.fail_write_at == self.write_count:
            raise RuntimeError("simulated write failure")

        self.files[path] = content


def test_apply_patch_to_existing_file():
    manager = FakeManager({
        "src/app.py": "VALUE = 1\n",
    })

    result = apply_changes_to_workspace(
        manager,
        "sandbox-1",
        {
            "files": [
                {
                    "path": "src/app.py",
                    "operation": "patch",
                    "patches": [
                        {
                            "old_text": "VALUE = 1",
                            "new_text": "VALUE = 2",
                        }
                    ],
                }
            ]
        },
    )

    assert manager.files["src/app.py"] == "VALUE = 2\n"
    assert result[0]["status"] == "modified"


def test_create_new_file():
    manager = FakeManager()

    apply_changes_to_workspace(
        manager,
        "sandbox-1",
        {
            "files": [
                {
                    "path": "src/new.py",
                    "operation": "create",
                    "content": "print('new')\n",
                }
            ]
        },
    )

    assert manager.files["src/new.py"] == "print('new')\n"


def test_validation_happens_before_any_write():
    manager = FakeManager({
        "src/app.py": "VALUE = 1\n",
    })

    with pytest.raises(ValueError):
        apply_changes_to_workspace(
            manager,
            "sandbox-1",
            {
                "files": [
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
                    {
                        "path": "../escape",
                        "operation": "create",
                        "content": "bad",
                    },
                ]
            },
        )

    assert manager.write_count == 0
    assert manager.files["src/app.py"] == "VALUE = 1\n"


def test_rolls_back_already_written_file_when_later_write_fails():
    manager = FakeManager(
        {
            "src/a.py": "A = 1\n",
            "src/b.py": "B = 1\n",
        },
        fail_write_at=2,
    )

    with pytest.raises(RuntimeError, match="Patch application failed"):
        apply_changes_to_workspace(
            manager,
            "sandbox-1",
            {
                "files": [
                    {
                        "path": "src/a.py",
                        "operation": "patch",
                        "patches": [
                            {
                                "old_text": "A = 1",
                                "new_text": "A = 2",
                            }
                        ],
                    },
                    {
                        "path": "src/b.py",
                        "operation": "patch",
                        "patches": [
                            {
                                "old_text": "B = 1",
                                "new_text": "B = 2",
                            }
                        ],
                    },
                ]
            },
        )

    assert manager.files["src/a.py"] == "A = 1\n"
    assert manager.files["src/b.py"] == "B = 1\n"