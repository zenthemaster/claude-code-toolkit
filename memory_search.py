#!/usr/bin/env python3
"""Search Claude Code's memory notes without filling the chat.

  python memory_search.py "deploy|rollback"
  python memory_search.py "deploy" --files
  python memory_search.py "deploy" --dir path/to/notes

A plain grep over many notes can return tens of thousands of characters. This prints at
most --max lines, shortens each one around the match, and says how many were left out.
Without --dir it searches the memory folder of the current project.
"""

import argparse
import re
import sys
from pathlib import Path


def project_memory(cwd):
    """Claude Code names a project folder after its path, with other characters as dashes."""
    return Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(cwd)) / "memory"


def shorten(line, match, width):
    if len(line) <= width:
        return line
    start = max(0, match.start() - width // 3)
    end = start + width
    return ("…" if start else "") + line[start:end] + ("…" if end < len(line) else "")


def main():
    ap = argparse.ArgumentParser(description="Search memory notes with a short result.")
    ap.add_argument("pattern", help="regular expression, upper and lower case are the same")
    ap.add_argument("--dir", type=Path, default=project_memory(Path.cwd()))
    ap.add_argument("--max", type=int, default=40, help="most lines to print")
    ap.add_argument("--width", type=int, default=160, help="most characters per line")
    ap.add_argument("--files", action="store_true", help="print file names and counts only")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        pattern = re.compile(a.pattern, re.I)
    except re.error as e:
        ap.error(f"bad pattern: {e}")
    if not a.dir.is_dir():
        ap.error(f"no such folder: {a.dir}")

    found = {}
    for path in sorted(a.dir.rglob("*.md")):
        for number, line in enumerate(path.read_text("utf-8", errors="replace").splitlines(), 1):
            line = line.strip()
            match = pattern.search(line)
            if match:
                text = f"{path.name}:{number}: {shorten(line, match, a.width)}"
                found.setdefault(path.name, []).append(text)

    total = sum(map(len, found.values()))
    if a.files:
        lines = [f"{len(v):4}  {k}" for k, v in sorted(found.items(), key=lambda x: -len(x[1]))]
    else:
        lines = [text for texts in found.values() for text in texts]
    print("\n".join([*lines[: a.max], f"-- {total} matching lines in {len(found)} files"]))
    if len(lines) > a.max:
        print(f"-- {len(lines) - a.max} not shown: use a narrower pattern or a larger --max")


if __name__ == "__main__":
    main()
