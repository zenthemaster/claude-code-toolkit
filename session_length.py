#!/usr/bin/env python3
"""Claude Code hook: say when a session is too long and ask for a hand-over note.

Wire it to the UserPromptSubmit event (see README). It reads the new part of the
transcript on each prompt and speaks once per step, when either of these grows:
  - the context size, taken from the last message in the transcript
  - the number of compactions

Settings (environment variables):
  SESSION_FIRST_K       first warning, in thousands of tokens (default 150)
  SESSION_STEP_K        then again after this many more (default 50)
  SESSION_HANDOVER_DIR  where Claude writes the note (default: handovers, in the project)
  SESSION_LENGTH=off    no warnings in this session, for example in unattended jobs
"""

import json
import os
import sys
from pathlib import Path

COMPACT_STEPS = (2, 4, 6, 8)
STATE_DIR = Path(os.environ.get("SESSION_STATE_DIR") or Path.home() / ".claude" / "state" / "session-length")


def read_new_lines(path, state):
    """Update state from the complete transcript lines added since the last call."""
    if path.stat().st_size < state["offset"]:
        state.update(offset=0, compactions=0, tokens=0)
    with open(path, "rb") as f:
        f.seek(state["offset"])
        for raw in f:
            if not raw.endswith(b"\n"):
                break  # still being written
            state["offset"] += len(raw)
            if b"compact_boundary" not in raw and b'"usage"' not in raw:
                continue
            try:
                record = json.loads(raw)
            except ValueError:
                continue
            if record.get("subtype") == "compact_boundary":
                state["compactions"] += 1
                state["tokens"] = 0
            message = record.get("message")
            usage = message.get("usage") if isinstance(message, dict) else None
            if usage and not record.get("isSidechain"):  # subagents have their own context
                names = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                state["tokens"] = sum(usage.get(n) or 0 for n in names)


def current_step(state, first_k, step_k):
    by_compactions = sum(state["compactions"] >= n for n in COMPACT_STEPS)
    k = state["tokens"] // 1000
    by_context = 1 + (k - first_k) // step_k if k >= first_k else 0
    return max(by_compactions, by_context)


def main():
    if os.environ.get("SESSION_LENGTH", "").lower() == "off":
        return
    data = json.loads(sys.stdin.read())
    session, transcript = data["session_id"], Path(data["transcript_path"])
    if not transcript.is_file():
        return

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state_file = STATE_DIR / f"{Path(session).name}.json"
    state = {"offset": 0, "compactions": 0, "tokens": 0, "step": 0}
    if state_file.exists():
        state.update(json.loads(state_file.read_text("utf-8")))

    read_new_lines(transcript, state)
    first_k = int(os.environ.get("SESSION_FIRST_K", 150))
    step_k = int(os.environ.get("SESSION_STEP_K", 50))
    step = current_step(state, first_k, step_k)
    speak = step > state["step"]
    state["step"] = max(step, state["step"])
    state_file.write_text(json.dumps(state), "utf-8")
    if not speak:
        return

    why = f"{state['tokens'] // 1000}k tokens of context, {state['compactions']} compactions"
    folder = os.environ.get("SESSION_HANDOVER_DIR", "handovers")
    print(
        json.dumps(
            {
                "systemMessage": f"This session is long ({why}). Claude will write a hand-over note.",
                "hookSpecificOutput": {
                    "hookEventName": "UserPromptSubmit",
                    "additionalContext": (
                        f"SESSION TOO LONG ({why}). Answer the message or finish the small step you are on. "
                        f"Then write a hand-over note in {folder}/<topic>-<date>.md, under 80 lines: the goal, "
                        "what is done, what is left, the exact next steps, paths, branches and running jobs, "
                        "and what was tried and did not work. Mark each next step as (ran it), (read it) or "
                        "(assumed). End your reply by telling the user to run /clear and then ask you to "
                        "read that file. Do not start new large work in this session."
                    ),
                },
            }
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # a hook must never block the user
        print(f"session_length: {e!r}", file=sys.stderr)
