"""Track the agent's changes with git, inside the sandbox."""

import hashlib
import json
import shlex
from pathlib import PurePosixPath

from app.sandbox.patch_applier import validate_relative_path

GIT = (
    "git -c core.hooksPath=/dev/null -c core.quotePath=false "
    "-c user.name=HandOver -c user.email=handover@localhost "
    "-c safe.directory=/workspace"
)

EXCLUDES = (
    "node_modules/", ".venv/", "venv/", "__pycache__/", "*.pyc",
    ".pytest_cache/", ".handover/", "dist/", "build/", ".next/", "coverage/",
)

LOCKFILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
}

MAX_TOTAL_BYTES = 5_000_000


class GitWorkspace:

    def __init__(self, manager, sandbox_id: str):
        self.manager = manager
        self.sandbox_id = sandbox_id

    def sh(self, command: str, check: bool = True) -> str:
        result = self.manager.execute_command(self.sandbox_id, command)
        if check and result["exit_code"] != 0:
            raise RuntimeError(
                f"Workspace command failed: {result['output'][-500:]}"
            )
        return result["output"]

    def git(self, arguments: str, check: bool = True) -> str:
        return self.sh(f"{GIT} {arguments}", check)

    def start(self) -> str:
        """Remember the original commit. Returns its SHA."""
        self.sh("[ -d .git ] || git init -q .")
        self.sh(
            "mkdir -p .git/info && printf '%s\\n' "
            + " ".join(shlex.quote(item) for item in EXCLUDES)
            + " >> .git/info/exclude"
        )
        if not self.git("rev-parse -q --verify HEAD", check=False).strip():
            self.git("commit -q --allow-empty -m empty")
        base = self.git("rev-parse HEAD").strip()
        self.git("checkout -q -B handover-work")
        return base

    def apply_patch(self, patch: str) -> bool:
        """Apply a patch from an earlier run. False if it does not fit."""
        if not patch:
            return False
        self.manager.write_file(self.sandbox_id, ".handover/old.patch", patch)
        result = self.manager.execute_command(
            self.sandbox_id,
            f"{GIT} apply --index --whitespace=nowarn .handover/old.patch",
        )
        return result["exit_code"] == 0

    def _changed(self, base: str, target: str = "--cached"):
        raw = self.git(
            f"diff --name-status --no-renames -z {base} {target}"
        )
        parts = [part for part in raw.split("\0") if part]
        return list(zip(parts[1::2], parts[0::2]))

    def snapshot(self, base: str) -> list[str]:
        """
        Commit the agent's work locally, without files it must not change.
        Returns notes about anything that was put back.
        """
        self.git("add -A")
        changed = dict(self._changed(base))
        notes = []

        def put_back(path, reason):
            quoted = shlex.quote(path)
            if changed[path] == "A":
                self.git(f"rm -q -f --cached -- {quoted}")
                self.sh(f"rm -f -- {quoted}")
            else:
                self.git(f"checkout -q {base} -- {quoted}")
            notes.append(f"{path}: {reason}")

        for path in changed:
            name = PurePosixPath(path).name
            folder = PurePosixPath(path).parent

            try:
                validate_relative_path(path)
            except ValueError:
                put_back(path, "protected file, change was removed")
                continue

            # Installing packages creates or edits lockfiles on its own.
            manifest = "pyproject.toml" if name == "poetry.lock" else "package.json"
            if name in LOCKFILES and str(folder / manifest) not in changed:
                put_back(path, "lockfile changed by an install, not needed")

        # A changed package.json needs a matching lockfile.
        for path, status in changed.items():
            lock = PurePosixPath(path).parent / "package-lock.json"
            if (
                PurePosixPath(path).name == "package.json"
                and status == "M"
                and str(lock) not in changed
                and self.git(f"ls-files -- {shlex.quote(str(lock))}").strip()
            ):
                folder = shlex.quote(str(lock.parent))
                self.sh(
                    f"cd {folder} && timeout 240 npm install "
                    "--package-lock-only --ignore-scripts --no-audit --no-fund",
                    check=False,
                )
                self.git(f"add -- {shlex.quote(str(lock))}")

        self.git("commit -q --allow-empty -m 'HandOver snapshot'")
        return notes

    def restore_snapshot(self) -> None:
        """Remove anything that installs, tests or apps wrote."""
        self.git("reset -q --hard HEAD")
        self.git("clean -fdq")

    def visit(self, ref: str) -> None:
        self.restore_snapshot()
        self.git(f"checkout -q {ref}")

    def diff(self, base: str, path: str | None = None) -> str:
        self.git("add -A")
        suffix = f" -- {shlex.quote(path)}" if path else ""
        return self.git(f"diff --cached --no-renames {base}{suffix}")

    def changed_paths(self, base: str) -> list[str]:
        self.git("add -A")
        return [p for p, status in self._changed(base) if status != "D"]

    def collect(self, base: str) -> dict:
        """Everything the reviewer, the user and the publisher need."""
        changes, files, total = [], [], 0

        for path, letter in self._changed(base, "HEAD"):
            quoted = shlex.quote(path)
            stat = self.git(
                f"diff --numstat --no-renames {base} HEAD -- {quoted}"
            ).split("\t")
            binary = stat[0] == "-"
            mode, content = None, None

            if letter != "D":
                mode = self.git(f"ls-tree HEAD -- {quoted}").split()[0]
                content = self.git(
                    f"show HEAD:{quoted} | base64 -w0"
                ).strip()
                total += len(content)
                if total > MAX_TOTAL_BYTES:
                    raise RuntimeError("The change is too large to review.")

            changes.append({
                "path": path,
                "status": {"A": "added", "D": "deleted"}.get(letter, "modified"),
                "additions": 0 if binary else int(stat[0]),
                "deletions": 0 if binary else int(stat[1]),
                "diff": (
                    "Binary file" if binary
                    else self.git(f"diff --no-renames {base} HEAD -- {quoted}")
                ),
            })
            files.append({"path": path, "mode": mode, "content": content})

        return {
            "changes": changes,
            "files": files,
            "patch": self.git(f"diff --binary --no-renames {base} HEAD"),
            "changes_hash": hash_files(files),
        }

    def read_base64(self, path: str) -> str:
        return self.sh(f"base64 -w0 {shlex.quote(path)}").strip()


def hash_files(files: list[dict]) -> str:
    """Identifies exactly what the user approved."""
    return hashlib.sha256(
        json.dumps(files, sort_keys=True).encode()
    ).hexdigest()
