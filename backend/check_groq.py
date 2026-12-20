"""
Check that the real LLM works with HandOver's tools.

    python check_groq.py

Uses a few requests. Needs no Docker and changes none of your files.
"""

from app.agents.llm import get_llm
from app.agents.loop import FinishRejected, Tool, run_loop
from app.agents.prompts import CODER_PROMPT
from app.agents.tools import Workspace
from app.core.config import settings
from app.sandbox.patch_applier import apply_file_change

PATH = "src/Login.jsx"
START = """export default function Login() {
  return (
    <form>
      <h2 className="title">
        Sign In
      </h2>
      <button type="submit">Sign In</button>
    </form>
  );
}
"""
WANTED = START.replace("        Sign In\n", "        Welcome back\n")


def main():
    file = {"text": START}
    space = Workspace(None, None)
    space.targets = {PATH: {5}}

    def read(**_):
        return "\n".join(
            f"{i}| {line}" for i, line in enumerate(file["text"].split("\n"), 1)
        )

    def edit(path, old_text, new_text, line=None, **_):
        rows = [
            i for i, row in enumerate(file["text"].split("\n"), 1)
            if old_text.strip() in row
        ]
        if file["text"].count(old_text) > 1:
            row = space._choose_row(PATH, rows, line)
            if row is None:
                raise ValueError(f"old_text is on lines {rows}. Add line.")
            old_text, new_text = space._widen(
                file["text"], old_text, new_text, row
            )
        file["text"] = apply_file_change({
            "path": PATH, "operation": "patch",
            "patches": [{"old_text": old_text, "new_text": new_text}],
        }, file["text"])["content"]
        return f"{PATH} modified."

    def finish(summary="", **_):
        if file["text"] == START:
            raise FinishRejected("you have not changed any file.")
        return {"summary": summary}

    # The real tool descriptions, with an in-memory file behind them.
    tools = space.read_tools() + space.edit_tools()
    for tool in tools:
        tool.run = edit if tool.name == "edit_file" else read

    print(f"Model: {settings.LLM_MODEL}")
    result = run_loop(
        get_llm(), CODER_PROMPT,
        f'TASK:\nIn {PATH}, change the main heading from "Sign In" to '
        '"Welcome back". Do not change the button.\n\n'
        f"THE CODE, AS IT IS NOW:\n=== {PATH} ===\n{read()}",
        tools, Tool("finish_work", "Finish.", {"summary": {"type": "string"}},
                    finish, ("summary",)),
        6, lambda kind, text, data=None: print(f"  {text}"), "Coder",
    )

    if file["text"] == WANTED:
        print("\nOK: your model works with HandOver. Start a real task.")
        if not result:
            print("(It made the right edit but did not call finish.)")
    else:
        print("\nNOT OK: send this whole output. The file became:\n")
        print(file["text"])


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\nNOT OK: {type(error).__name__}: {str(error)[:800]}")
