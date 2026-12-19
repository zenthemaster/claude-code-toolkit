#!/usr/bin/env python3
"""Claude Code hook: stop heavy commands while the computer is short on memory.

Wire it to the PreToolUse event for Bash and PowerShell (see README). When free memory
is under the limit, commands such as test suites, builds and video renders are denied,
with a reason that Claude can act on. Light commands always run. If the hook itself
fails, the command runs: this protects the computer, it is not a security control.

Settings (environment variables):
  MEMORY_GUARD_GB    free memory needed for a heavy command, in GB (default 3.5)
  MEMORY_GUARD_HINT  extra advice for Claude, such as the name of another computer
  MEMORY_GUARD=off   switch it off for a session

Add the comment  # memory-ok  to a command to let it through.
"""

import ctypes
import json
import os
import re
import subprocess
import sys

HEAVY = re.compile(
    r"""(?ix)
    \bffmpeg\b(?!\s+-version)
  | \b(vitest|jest|pytest|playwright\s+test)\b
  | \b(npm|pnpm|yarn|bun)\s+(run\s+)?(test|build|typecheck|lint)\b
  | \bnpx\s+(tsc|remotion|next\s+build|vite\s+build)\b
  | \b(next|vite|remotion)\s+(build|render)\b
  | \btsc\b(?!\s+(-v|--version))
  | \b(docker|cargo|go)\s+build\b
"""
)
PASS = re.compile(r"#\s*memory-ok\b|^\s*(ssh|scp|rsync)\b", re.I)


def windows_free():
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "free", "ptotal", "pfree", "vtotal", "vfree", "extra")
        ]

    s = Status()
    s.length = ctypes.sizeof(Status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
        raise OSError("GlobalMemoryStatusEx failed")
    return s.free


def mac_free():
    out = subprocess.run(["vm_stat"], capture_output=True, text=True, check=True).stdout
    page = int(re.search(r"page size of (\d+)", out).group(1))
    pages = {k: int(v) for k, v in re.findall(r"Pages (\w+):\s+(\d+)", out)}
    return page * sum(pages.get(k, 0) for k in ("free", "inactive", "speculative"))


def linux_free():
    with open("/proc/meminfo", encoding="ascii") as f:
        return int(re.search(r"MemAvailable:\s+(\d+)", f.read()).group(1)) * 1024


def free_gb():
    read = {"win32": windows_free, "darwin": mac_free}.get(sys.platform, linux_free)
    return read() / 1024**3


def main():
    data = json.load(sys.stdin)
    if os.environ.get("MEMORY_GUARD", "").lower() == "off":
        return
    if data.get("tool_name") not in ("Bash", "PowerShell"):
        return
    command = (data.get("tool_input") or {}).get("command", "")
    if PASS.search(command) or not HEAVY.search(command):
        return
    limit, free = float(os.environ.get("MEMORY_GUARD_GB", 3.5)), free_gb()
    if free >= limit:
        return
    hint = os.environ.get("MEMORY_GUARD_HINT", "Wait until memory is free, or run a smaller part of the job.")
    reason = (
        f"Only {free:.1f} GB of memory is free and a heavy command needs {limit:g} GB. {hint} "
        "If the command is really light, add the comment # memory-ok to it."
    )
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason,
                }
            }
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # fail open
        print(f"memory_guard: {e!r}", file=sys.stderr)
