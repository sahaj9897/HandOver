"""Tools that let the agents explore and edit the cloned repository."""

import re
import shlex

from app.agents.loop import Tool
from app.agents.toolcalls import parse_place
from app.sandbox.git_workspace import GitWorkspace
from app.sandbox.patch_applier import validate_relative_path
from app.sandbox.patch_executor import (
    _inspect_workspace_file,
    _remove_created_file,
    apply_changes_to_workspace,
)
from app.sandbox.verifier import check_syntax, run_in

MAX_READ_LINES = 220
MAX_OUTPUT = 5000

HIDE = " ".join(
    shlex.quote(f":(exclude,glob)**/{name}")
    for name in (
        ".env", ".env.*", "*.pem", "*.key", "package-lock.json",
        "yarn.lock", "pnpm-lock.yaml", "*.min.js", "*.svg", "*.map",
    )
)

TEXT = {"type": "string"}
NUMBER = {"type": "integer"}


class Workspace:

    def __init__(self, manager, sandbox_id):
        self.manager = manager
        self.sandbox_id = sandbox_id
        self.repo = GitWorkspace(manager, sandbox_id)
        # path -> the lines that matter for this task. See focus_on().
        self.focus: dict[str, list[tuple[int, int]]] = {}
        # path -> single lines that the task or the plan named.
        self.targets: dict[str, set[int]] = {}

    # ---------------- exploring ----------------

    def files(self) -> list[str]:
        raw = self.repo.git("ls-files -co --exclude-standard -z")
        return sorted({path for path in raw.split("\0") if path})

    def list_files(self, path="", **_):
        path = path.strip().strip("/").removeprefix("./")
        prefix = f"{path}/" if path and path != "." else ""
        files = [f for f in self.files() if f.startswith(prefix)]
        shown = files[:200]
        more = f"\n... and {len(files) - 200} more" if len(files) > 200 else ""
        return "\n".join(shown) + more or "No files here."

    def search_code(self, query, path="", **_):
        path = path.strip().removeprefix("./").strip("/") or "."
        # A file name as the query: the model wants to find that file.
        if "/" in query and query.strip("./ ") in self.files():
            return self.read_file(query.strip("./ "))
        target = shlex.quote(path)
        result = self.manager.execute_command(
            self.sandbox_id,
            f"git grep -n -I -i -F --untracked -e {shlex.quote(query)} "
            f"-- {target} {HIDE} | cut -c1-200 | head -40",
        )
        return result["output"].strip() or f"No matches for {query!r}."

    def find_path(self, path) -> str:
        """Accept "Login.jsx" or "./src/Login.jsx" when it is clear."""
        path = str(path).strip().replace("\\", "/").removeprefix("./")
        path = path.removeprefix("/workspace/").strip("/")
        files = self.files()
        if path in files:
            return path
        same = [f for f in files if f.endswith("/" + path)]
        return same[0] if len(same) == 1 else path

    def read_file(self, path, line_start=None, line_end=None, **_):
        path = self.find_path(path)
        content = _inspect_workspace_file(self.manager, self.sandbox_id, path)

        if content is None:
            return f"Error: {path} does not exist."

        lines = content.splitlines()

        if not line_start and len(content) > MAX_OUTPUT and path in self.focus:
            # A long file without a range: show the parts about the task.
            return "\n\n".join(
                self.read_file(path, *place) for place in self.focus[path]
            )[:MAX_OUTPUT + 1500]

        start = min(max(1, line_start or 1), max(1, len(lines)))
        end = min(
            len(lines),
            max(start, line_end or start + MAX_READ_LINES - 1),
            start + MAX_READ_LINES - 1,
        )
        output, size, last = [], 0, start - 1

        for number in range(start, end + 1):
            line = f"{number}| {lines[number - 1]}"
            if size + len(line) > MAX_OUTPUT and output:
                break
            output.append(line[:2000])
            size += len(line)
            last = number

        note = (
            f"\n[Lines {start}-{last} of {len(lines)}. Read on from line "
            f"{last + 1}.]" if last < len(lines)
            else f"\n[End of file, {len(lines)} lines.]"
        )
        return "\n".join(output) + note

    def focus_on(self, *texts, places=()):
        """
        Find the code that the task and the plan talk about, without an LLM:
        file names, line numbers and quoted text.
        """
        text = "\n".join(filter(None, texts))
        files = self.files()
        found: dict[str, list[tuple[int, int]]] = {}

        for item in places:
            place = parse_place(item)
            if place:
                path = self.find_path(place["path"])
                if path in files:
                    rows = found.setdefault(path, [])
                    if place.get("line_start"):
                        first = place["line_start"]
                        rows.append((first, place.get("line_end") or first))

        for word in re.findall(r"[\w@.\-/\\]*\w\.\w{1,5}\b", text):
            path = self.find_path(word)
            if path in files:
                found.setdefault(path, [])

        numbers = [int(n) for n in re.findall(r"\blines? (?:around )?~?(\d+)", text)]
        quoted = [
            q for q in re.findall(r"[\"'`\u201c]([^\"'`\u201c\u201d\n]{2,80})[\"'`\u201d]", text)
            if q not in files
        ]

        self.focus, self.targets = {}, {}
        for path, rows in list(found.items())[:5]:
            try:
                content = _inspect_workspace_file(
                    self.manager, self.sandbox_id, path
                )
            except (ValueError, RuntimeError):
                continue  # A protected or binary file.
            if content is None:
                continue
            lines = content.splitlines()
            rows = [row for row in rows if row[0] <= len(lines)]
            if len(found) == 1:
                rows += [(n, n) for n in numbers if n <= len(lines)]
            self.targets[path] = {a for a, b in rows if a == b}
            for phrase in quoted:
                hits = [
                    i for i, line in enumerate(lines, 1)
                    if phrase.lower() in line.lower()
                ]
                rows += [(i, i) for i in hits[:4]]
            self.focus[path] = self._windows(rows, len(lines))
        return self.focus

    @staticmethod
    def _windows(rows, length, around=12):
        """Join rows that are near each other into ranges to show."""
        result = []
        for first, last in sorted(rows):
            first, last = max(1, first - around), min(length, last + around)
            if result and first <= result[-1][1] + 1:
                result[-1] = (result[-1][0], max(last, result[-1][1]))
            else:
                result.append((first, last))
        return result[:4] or [(1, min(length, 120))]

    def excerpts(self, limit=5000) -> str:
        """The code in focus, with line numbers, ready for a prompt."""
        parts, size = [], 0
        for path, windows in self.focus.items():
            content = _inspect_workspace_file(
                self.manager, self.sandbox_id, path
            ) or ""
            if len(content) < 3500:
                windows = [(1, MAX_READ_LINES)]
            for window in windows:
                text = f"=== {path} ===\n{self.read_file(path, *window)}"
                if size + len(text) > limit and parts:
                    return "\n\n".join(parts)
                parts.append(text[:limit])
                size += len(text)
        return "\n\n".join(parts)

    # ---------------- editing ----------------

    def _apply(self, change):
        result = apply_changes_to_workspace(
            self.manager, self.sandbox_id, {"files": [change]}
        )[0]

        # -f keeps a new file even if .gitignore would hide it.
        if result["status"] == "created":
            self.repo.git(f"add -f -- {shlex.quote(result['path'])}")

        errors = check_syntax(
            self.manager, self.sandbox_id, [result["path"]]
        )
        message = f"{result['path']} {result['status']}.\n{result['diff'][:1500]}"

        if errors:
            message += f"\nSYNTAX ERROR, fix it now:\n{errors[-800:]}"

        return message

    def edit_file(self, path, old_text, new_text, line=None, **_):
        path = self.find_path(path)
        content = _inspect_workspace_file(self.manager, self.sandbox_id, path)

        if content is None:
            raise ValueError(f"{path} does not exist. Use create_file.")

        if old_text == new_text:
            raise ValueError("old_text and new_text are the same.")

        # Short text such as "Sign In" is often in a file more than once.
        # Use the line the model names, or let it choose.
        plain = content.replace("\r\n", "\n")
        count = plain.count(old_text) if old_text else 0

        if count > 1:
            rows, at = [], -1
            for _ in range(count):
                at = plain.index(old_text, at + 1)
                rows.append(plain.count("\n", 0, at) + 1)
            row = self._choose_row(path, rows, line)

            if row is None:
                lines = plain.split("\n")
                shown = "\n".join(
                    f"line {r}: {lines[r - 1].strip()[:140]}"
                    for r in rows[:8]
                )
                raise ValueError(
                    f"old_text is in {path} {count} times:\n{shown}\n"
                    "Call edit_file again and add line with the right number."
                )

            # Replace the whole lines, with lines around them if needed.
            old_text, new_text = self._widen(plain, old_text, new_text, row)

        try:
            return self._apply({
                "path": path,
                "operation": "patch",
                "patches": [{"old_text": old_text, "new_text": new_text}],
            })
        except ValueError as exc:
            if "matched 0 times" in str(exc):
                if new_text and new_text in plain:
                    return (
                        f"{path} already contains new_text. This edit is "
                        "done. Go on, or finish."
                    )
                raise ValueError(
                    f"old_text is not in {path}.\n{self._hint(path, old_text)}"
                ) from exc
            raise

    def _choose_row(self, path, rows, line):
        """Which of several places is meant? None if that is not clear."""
        if line:
            distances = sorted((abs(row - line), row) for row in rows)
            if distances[0][0] <= 5 and distances[0][0] < distances[1][0]:
                return distances[0][1]
            return None
        # The plan or the task named one of these lines.
        named = [row for row in rows if row in self.targets.get(path, ())]
        return named[0] if len(named) == 1 else None

    @staticmethod
    def _widen(text, old_text, new_text, row):
        """Add neighbouring lines until the text occurs only once."""
        lines = text.split("\n")
        first, last = row - 1, row - 1 + old_text.count("\n")
        before = "\n".join(lines[first:last + 1])
        after = before.replace(old_text, new_text, 1)

        while text.count(before) > 1 and (first > 0 or last < len(lines) - 1):
            if first > 0:
                first -= 1
                before = lines[first] + "\n" + before
                after = lines[first] + "\n" + after
            if last < len(lines) - 1:
                last += 1
                before += "\n" + lines[last]
                after += "\n" + lines[last]
        return before, after

    def apply_patch(self, patch, **_):
        """The "*** Begin Patch" format that OpenAI's models know."""
        done = []
        parts = re.split(r"^\*\*\* (Update|Add|Delete) File: (.+)$", patch, flags=re.M)

        for kind, path, body in zip(parts[1::3], parts[2::3], parts[3::3]):
            path = path.strip()
            body = body.split("*** End Patch")[0].strip("\n")
            if kind == "Add":
                done.append(self.create_file(path, "\n".join(
                    line[1:] for line in body.split("\n") if line[:1] == "+"
                ) + "\n"))
            elif kind == "Delete":
                done.append(self.delete_file(path, "patch"))
            else:
                for hunk in re.split(r"^@@.*$\n?", body, flags=re.M):
                    rows = [r for r in hunk.split("\n") if not r.startswith("***")]
                    old = "\n".join(r[1:] for r in rows if r[:1] != "+").strip("\n")
                    new = "\n".join(r[1:] for r in rows if r[:1] != "-").strip("\n")
                    if old != new:
                        done.append(self.edit_file(path, old, new))

        if not done:
            raise ValueError("The patch could not be read. Use edit_file.")
        return "\n".join(done)

    def _hint(self, path, old_text):
        """Show where the text probably is, to save the model a step."""
        content = _inspect_workspace_file(self.manager, self.sandbox_id, path)
        lines = (content or "").splitlines()

        for wanted in filter(None, map(str.strip, old_text.splitlines())):
            for index, line in enumerate(lines):
                if line.strip() == wanted:
                    start = max(0, index - 2)
                    near = "\n".join(lines[start:index + 12])
                    return f"The file has this near line {index + 1}:\n{near}"

        return "None of those lines are in the file. Read the file first."

    def create_file(self, path, content, **_):
        path = path.strip().removeprefix("./").removeprefix("/workspace/")
        return self._apply(
            {"path": path, "operation": "create", "content": content}
        )

    def delete_file(self, path, reason="", **_):
        path = validate_relative_path(self.find_path(path))
        if _inspect_workspace_file(self.manager, self.sandbox_id, path) is None:
            return f"Error: {path} does not exist."
        _remove_created_file(self.manager, self.sandbox_id, path)
        return f"{path} deleted."

    def run_command(self, command, directory=".", **_):
        result = run_in(
            self.manager, self.sandbox_id, directory or ".", command, 120
        )
        output = re.sub(r"\x1b\[[0-9;]*m", "", result["output"])
        if len(output) > 3500:
            output = output[:1000] + "\n[...]\n" + output[-2500:]
        return f"Exit code {result['exit_code']}\n{output}"

    # ---------------- tool lists ----------------

    def read_tools(self):
        return [
            Tool(
                "search_code",
                "Find text in the repository (not case-sensitive, no regex). "
                "Returns path:line:text.",
                {"query": TEXT, "path": TEXT}, self.search_code, ("query",),
            ),
            Tool(
                "read_file",
                "Read lines line_start to line_end of a file. The 'N| ' prefix is the line "
                "number and is not part of the file.",
                {"path": TEXT, "line_start": NUMBER, "line_end": NUMBER},
                self.read_file, ("path",),
            ),
            Tool(
                "list_files", "List the files in a folder.",
                {"path": TEXT}, self.list_files,
            ),
        ]

    def command_tool(self):
        return Tool(
            "run_command",
            "Run a shell command in the sandbox, such as one test file. "
            "120 second limit. Do not edit files with it.",
            {"command": TEXT, "directory": TEXT},
            self.run_command, ("command",),
        )

    def edit_tools(self):
        return [
            Tool(
                "edit_file",
                "Replace one piece of text. Copy old_text from the file, "
                "without line numbers. It must occur once. Keep it short: "
                "only the lines that change. Add line, the line number, if "
                "the text is in the file more than once.",
                {"path": TEXT, "old_text": TEXT, "new_text": TEXT,
                 "line": NUMBER},
                self.edit_file, ("path", "old_text", "new_text"),
            ),
            Tool(
                "create_file", "Create a new file.",
                {"path": TEXT, "content": TEXT},
                self.create_file, ("path", "content"),
            ),
            Tool(
                "delete_file", "Delete a file the task makes unnecessary.",
                {"path": TEXT, "reason": TEXT},
                self.delete_file, ("path", "reason"),
            ),
            Tool(
                "apply_patch", "", {"patch": TEXT}, self.apply_patch,
                ("patch",), hidden=True,
            ),
            self.command_tool(),
        ]

    # ---------------- first look ----------------

    def overview(self, task: str, limit: int = 5000) -> str:
        """File list plus search hits for the task, to save model calls."""
        files = [
            f for f in self.files()
            if not re.search(
                r"\.(png|jpe?g|gif|svg|ico|mp4|webm|woff2?|ttf|pdf|zip|pyc)$",
                f, re.I,
            )
        ]
        words = [
            word for word in dict.fromkeys(
                re.findall(r"[A-Za-z_][A-Za-z0-9_.-]{3,}", task)
            )
            if word.lower() not in STOP_WORDS
        ][:12]

        hits: dict[str, list[str]] = {}
        for word in words:
            found = self.manager.execute_command(
                self.sandbox_id,
                f"git grep -l -I -i -F --untracked -e {shlex.quote(word)} "
                f"-- . {HIDE} | head -8",
            )["output"].split("\n")
            for path in filter(None, found):
                hits.setdefault(path, []).append(word)

        ranked = sorted(hits, key=lambda p: -len(hits[p]))[:10]
        tree = "\n".join(files)

        if len(tree) > limit:
            counts: dict[str, int] = {}
            for path in files:
                folder = "/".join(path.split("/")[:-1][:3]) or "."
                counts[folder] = counts.get(folder, 0) + 1
            tree = "\n".join(
                f"{folder}/ ({count} files)"
                for folder, count in sorted(counts.items())
            )[:limit]

        related = "\n".join(
            f"- {path} (contains: {', '.join(hits[path][:5])})"
            for path in ranked
        )
        return f"FILES:\n{tree}\n\nFILES THAT MENTION THE TASK:\n{related or 'none'}"


STOP_WORDS = {
    "this", "that", "with", "from", "have", "should", "would", "when",
    "then", "them", "they", "into", "also", "make", "sure", "please",
    "code", "file", "files", "test", "tests", "project", "repository",
    "change", "update", "existing", "function", "inside", "both", "using",
    "only", "does", "work", "working", "need", "want", "correct", "fix",
}
