#!/usr/bin/env python3
"""Show where the usage of your Claude Code sessions goes.

  python session_cost.py                     # the 15 newest sessions
  python session_cost.py --limit 50
  python session_cost.py path/to/projects

Cost is given in "input units": 1 unit = the price of one normal input token. It uses
the usual ratios (cache read 0.1, 5-minute cache write 1.25, 1-hour cache write 2,
output 5), so it compares sessions. It is not a bill.

Columns:
  messages    model replies
  compact     times the session was compacted
  peak        largest context, in tokens
  rewrites    single cache writes of 30,000 tokens or more (most of the context was cached again)
  rereads     files read before a compaction and read again after it
  cost/msg    input units per reply, the fair way to compare a short and a long session
"""

import argparse
import json
from pathlib import Path

READ, WRITE_5M, WRITE_1H, OUTPUT = 0.1, 1.25, 2.0, 5.0
BIG_WRITE = 30_000


def scan(path):
    usage, compactions, rereads = {}, 0, 0
    before, since = set(), set()  # files read before, and since, the last compaction
    tools = set()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if record.get("subtype") == "compact_boundary":
                compactions += 1
                before |= since
                since = set()
                continue
            message = record.get("message")
            if not isinstance(message, dict):
                continue
            if message.get("usage") and message.get("id"):
                # One reply is stored on several lines with the same id: count it once.
                usage[message["id"]] = message["usage"]
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict) or block.get("type") != "tool_use" or block.get("id") in tools:
                    continue
                tools.add(block.get("id"))
                file = (block.get("input") or {}).get("file_path") if block.get("name") == "Read" else None
                if file:
                    rereads += file in before
                    since.add(file)

    cost = peak = rewrites = 0
    for u in usage.values():
        fresh, read = u.get("input_tokens") or 0, u.get("cache_read_input_tokens") or 0
        written = u.get("cache_creation_input_tokens") or 0
        hour = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
        cost += fresh + read * READ + (written - hour) * WRITE_5M + hour * WRITE_1H
        cost += (u.get("output_tokens") or 0) * OUTPUT
        peak = max(peak, fresh + read + written)
        rewrites += written >= BIG_WRITE
    return {
        "session": path.stem[:12],
        "messages": len(usage),
        "compact": compactions,
        "peak": peak,
        "rewrites": rewrites,
        "rereads": rereads,
        "cost": cost,
    }


def main():
    ap = argparse.ArgumentParser(description="Show where the usage of your Claude Code sessions goes.")
    ap.add_argument("folder", nargs="?", type=Path, default=Path.home() / ".claude" / "projects")
    ap.add_argument("--limit", type=int, default=15, help="how many of the newest sessions to read")
    a = ap.parse_args()
    files = sorted(a.folder.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[: a.limit]
    rows = [r for r in map(scan, files) if r["messages"]]
    if not rows:
        raise SystemExit(f"no sessions found in {a.folder}")
    print(
        f"{'session':13}{'messages':>9}{'compact':>9}{'peak':>11}{'rewrites':>10}{'rereads':>9}{'cost/msg':>11}"
    )
    for r in sorted(rows, key=lambda r: -r["cost"]):
        print(
            f"{r['session']:13}{r['messages']:9}{r['compact']:9}{r['peak']:11,}"
            f"{r['rewrites']:10}{r['rereads']:9}{r['cost'] / r['messages']:11,.0f}"
        )


if __name__ == "__main__":
    main()
