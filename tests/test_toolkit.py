import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import memory_guard  # noqa: E402
import memory_search  # noqa: E402
import session_cost  # noqa: E402


def run(script, *args, stdin="", **env):
    return subprocess.run(
        [sys.executable, str(ROOT / script), *map(str, args)],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1", **env},
    )


def reply(message_id, tokens, files=(), **extra):
    content = [
        {"type": "tool_use", "id": f"{message_id}-{f}", "name": "Read", "input": {"file_path": f}}
        for f in files
    ]
    usage = {"input_tokens": tokens, "output_tokens": 10}
    return json.dumps({"message": {"id": message_id, "usage": usage, "content": content}, **extra}) + "\n"


COMPACT = json.dumps({"subtype": "compact_boundary"}) + "\n"


class MemoryGuard(unittest.TestCase):
    def ask(self, command, limit, **env):
        data = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
        r = run("memory_guard.py", stdin=data, MEMORY_GUARD_GB=str(limit), **env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return "deny" in r.stdout

    def test_reads_this_computer(self):
        self.assertGreater(memory_guard.free_gb(), 0)

    def test_heavy_command_is_denied_when_memory_is_low(self):
        self.assertTrue(self.ask("npm run build", 99999))

    def test_heavy_command_runs_when_memory_is_free(self):
        self.assertFalse(self.ask("npm run build", 0))

    def test_light_marked_and_remote_commands_run(self):
        for command in ("git status", "npm test # memory-ok", "ssh box npm test"):
            self.assertFalse(self.ask(command, 99999), command)

    def test_off_switch(self):
        self.assertFalse(self.ask("npm test", 99999, MEMORY_GUARD="off"))

    def test_bad_input_never_blocks(self):
        r = run("memory_guard.py", stdin="not json")
        self.assertEqual((r.returncode, r.stdout), (0, ""))


class SessionLength(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.chat = self.dir / "chat.jsonl"
        self.chat.write_text("", "utf-8")

    def prompt(self, *lines, **env):
        with open(self.chat, "a", encoding="utf-8", newline="") as f:
            f.writelines(lines)
        data = json.dumps({"session_id": "s1", "transcript_path": str(self.chat)})
        r = run("session_length.py", stdin=data, SESSION_STATE_DIR=str(self.dir / "state"), **env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout)["systemMessage"] if r.stdout else None

    def test_speaks_once_per_step(self):
        self.assertIsNone(self.prompt(reply("a", 100_000)))
        self.assertIn("160k", self.prompt(reply("b", 160_000)))
        self.assertIsNone(self.prompt(reply("c", 170_000)))
        self.assertIn("205k", self.prompt(reply("d", 205_000)))

    def test_counts_compactions(self):
        self.assertIsNone(self.prompt(COMPACT))
        self.assertIn("2 compactions", self.prompt(COMPACT))

    def test_ignores_subagents(self):
        self.assertIsNone(self.prompt(reply("a", 900_000, isSidechain=True)))

    def test_half_written_line_is_read_next_time(self):
        line = reply("a", 160_000)
        self.assertIsNone(self.prompt(line[:30]))
        self.assertIn("160k", self.prompt(line[30:]))

    def test_off_switch(self):
        self.assertIsNone(self.prompt(reply("a", 900_000), SESSION_LENGTH="off"))


class SessionCost(unittest.TestCase):
    def scan(self, *lines):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "s.jsonl"
            path.write_text("".join(lines), "utf-8")
            return session_cost.scan(path)

    def test_repeated_lines_of_one_reply_count_once(self):
        r = self.scan(reply("a", 100), reply("a", 100), reply("b", 100))
        self.assertEqual((r["messages"], r["cost"]), (2, 300))

    def test_only_reads_across_a_compaction_are_rereads(self):
        r = self.scan(reply("a", 1, ["x"]), reply("b", 1, ["x"]), COMPACT, reply("c", 1, ["x", "y"]))
        self.assertEqual((r["rereads"], r["compact"]), (1, 1))


class MemorySearch(unittest.TestCase):
    def search(self, *args):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "a.md").write_text("deploy one\nother\nDeploy two\n" + "x" * 500 + " deploy", "utf-8")
            return run("memory_search.py", "deploy", "--dir", d, *args).stdout

    def test_finds_and_shortens(self):
        out = self.search("--width", 60)
        self.assertIn("3 matching lines in 1 files", out)
        self.assertLess(max(map(len, out.splitlines())), 80)

    def test_says_what_is_hidden(self):
        self.assertIn("2 not shown", self.search("--max", 1))

    def test_project_folder_name(self):
        self.assertEqual(memory_search.project_memory("C:\\Work\\my_app").parent.name, "C--Work-my-app")


if __name__ == "__main__":
    unittest.main()
