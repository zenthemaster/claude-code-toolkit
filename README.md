# claude-code-toolkit

Four small tools for people who use [Claude Code](https://code.claude.com/docs) all day. Each is one Python file with no packages to install. They work on Windows, macOS and Linux with Python 3.11 or newer.

| Tool | What it does |
|---|---|
| `session_length.py` | hook: says when a session is too long and asks Claude for a hand-over note |
| `memory_guard.py` | hook: stops heavy commands while your computer is short on memory |
| `session_cost.py` | shows which sessions use the most, and why |
| `memory_search.py` | searches Claude's memory notes without filling the chat |

## Set up the hooks

Copy the parts you want from [examples/settings.json](examples/settings.json) into `~/.claude/settings.json`, and change the paths. A hook that fails never blocks your work.

### Session length

Long sessions cost more, because the whole context is read again for every reply. This hook speaks at 150,000 tokens, then every 50,000 more, and after repeated compactions. Claude then writes a short note with the goal, the next steps, and what did not work. You clear the chat and continue from the note.

| Variable | Default | Meaning |
|---|---|---|
| `SESSION_FIRST_K` | 150 | first warning, in thousands of tokens |
| `SESSION_STEP_K` | 50 | next warnings |
| `SESSION_HANDOVER_DIR` | `handovers` | where the note goes |
| `SESSION_LENGTH` | | `off` for no warnings |

### Memory guard

When less than 3.5 GB of memory is free, commands such as `npm test`, `docker build` and `ffmpeg` are denied with a reason. Light commands always run. Add the comment `# memory-ok` to let one command through.

| Variable | Default | Meaning |
|---|---|---|
| `MEMORY_GUARD_GB` | 3.5 | free memory a heavy command needs |
| `MEMORY_GUARD_HINT` | | advice for Claude, such as "run it on the build server" |
| `MEMORY_GUARD` | | `off` to switch it off |

It looks for words in the command, so a harmless command that contains `ffmpeg` can be denied too.

## Session cost

```
python session_cost.py --limit 20
```

Example output:

```
session       messages  compact       peak  rewrites  rereads   cost/msg
3f1c2a90-77b       429        0    804,346        13        0     63,328
a81e6d02-5c4       105        2    166,721         5        9     21,814
```

One cost unit is the price of one normal input token. It uses fixed price ratios, so it compares sessions. It is not a bill. Run the script with `--help`, or read the top of the file, for the columns.

## Memory search

```
python memory_search.py "deploy|rollback"
python memory_search.py "deploy" --files
```

It prints at most 40 short lines and says how many were left out.

## Good to know

These tools read Claude Code's transcript files. Anthropic may change that format, and then the numbers could be wrong until the tools are updated. Nothing leaves your computer. This project is not made by or linked to Anthropic.

## Tests

```
python -m unittest tests.test_toolkit
```

## Licence

MIT. See [LICENSE](LICENSE).
