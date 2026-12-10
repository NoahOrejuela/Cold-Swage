import json
import os
import time
import unittest

from fletch import config
from fletch.audit import Audit, verify
from fletch.model import parse_reply
from fletch.tools import ConfigError, Registry, ToolError, load_tools, parse_tool

from helpers import OperatorCase


class Arguments(OperatorCase):
    def setUp(self):
        super().setUp()
        op = config.load(self.root)
        self.reg = Registry(op.tools, op.root, op.levels["high"], scope=op.scope)
        self.read = op.tools["read_log"]

    def test_values_are_checked_before_anything_runs(self):
        bad = [{"file": "../../etc/passwd"}, {"file": "-n"}, {"file": "a\nb"}, {"file": "a.log", "extra": 1},
               {"file": "a.log", "lines": 0}, {"file": "a.log", "lines": "1; rm"}, {"file": "a.log", "lines": True},
               {}, {"file": ""}]
        for args in bad:
            with self.subTest(args=args), self.assertRaises(ToolError):
                self.read.argv(args)

    def test_null_means_default(self):
        self.assertEqual(self.read.argv({"file": "a.log", "lines": None}),
                         ["python", "scripts/logs.py", "tail", "200", "sample_logs/a.log"])

    def test_grep_no_match_is_an_answer(self):
        status, text, _ = self.reg.call("search_logs", {"pattern": "zzzz-none", "file": "inventory.log"},
                                        frozenset({"search_logs"}))
        self.assertEqual((status, text.strip()), ("ok", "no matching lines"))

    def test_dry_run_checks_but_does_not_execute(self):
        self.reg.dry_run = True
        status, text, _ = self.reg.call("isolate_host", {"host": "wks07"}, frozenset({"isolate_host"}))
        self.assertEqual(status, "dry_run")
        self.assertIn("[dry run]", text)
        with self.assertRaises(ToolError):
            self.reg.call("isolate_host", {"host": "wks07;reboot"}, frozenset({"isolate_host"}))

    def test_python_means_the_running_interpreter(self):
        import sys
        captured = {}
        import fletch.tools as ft
        real = ft.run_command
        ft.run_command = lambda argv, **kw: (captured.setdefault("argv", argv), ("ok", True))[1]
        try:
            self.reg.call("read_log", {"file": "inventory.log"}, frozenset({"read_log"}))
        finally:
            ft.run_command = real
        self.assertEqual(captured["argv"][0], sys.executable)

    def test_timeout_stops_the_tool(self):
        (self.root / "scripts" / "slow.py").write_text("import time\ntime.sleep(30)\n")
        t = parse_tool({"name": "slow", "risk": "read", "command": ["python", "scripts/slow.py"], "timeout": 1},
                       frozenset({"python"}), self.root)
        self.reg.tools["slow"] = t
        started = time.monotonic()
        status, text, _ = self.reg.call("slow", {}, frozenset({"slow"}))
        self.assertEqual(status, "failed")
        self.assertLess(time.monotonic() - started, 10)


class Config(OperatorCase):
    def tool(self, **kw):
        raw = {"name": "t", "risk": "read", "command": ["tail", "x"], **kw}
        return parse_tool(raw, frozenset({"python"}), self.root)

    def test_program_rules(self):
        bad = [dict(command=["bash", "-c", "x"]), dict(command=["python", "-c", "print(1)"]),
               dict(command=["python", "../outside.py"]), dict(command=["{prog}", "x"], args={"prog": {"type": "string"}}),
               dict(command=["tail", "{missing}"]), dict(risk="change"), dict(risk="root"),
               dict(name="Bad Name"), dict(surprise=1)]
        for kw in bad:
            with self.subTest(kw=kw), self.assertRaises(ConfigError):
                self.tool(**kw)
        self.assertEqual(self.tool(command=["python", "scripts/respond.py"], risk="change").risk, "change")

    def test_duplicate_tool(self):
        text = (self.root / "tools.toml").read_text()
        (self.root / "tools.toml").write_text(text + '\n[[tool]]\nname = "read_log"\nrisk = "read"\ncommand = ["cat", "x"]\n')
        with self.assertRaises(ConfigError):
            load_tools(self.root / "tools.toml")


class AuditChain(OperatorCase):
    def test_chain_detects_edit_removal_insertion(self):
        log = self.state / "audit.jsonl"
        a = Audit(log)
        for i in range(4):
            a.write("tool", n=i, args={"x": [1, 2]})
        self.assertTrue(verify(log)[0])
        if os.name != "nt":  # Windows has no owner-only mode bits; the file is still created there
            self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        lines = log.read_text().splitlines()

        edited = json.loads(lines[1])
        edited["n"] = 99
        for label, new in (("edit", [lines[0], json.dumps(edited), *lines[2:]]),
                           ("remove", [lines[0], *lines[2:]]),
                           ("insert", [lines[0], lines[1], lines[1], *lines[2:]])):
            log.write_text("\n".join(new) + "\n")
            with self.subTest(label):
                self.assertFalse(verify(log)[0])


class Replies(unittest.TestCase):
    def test_bad_arguments_become_none(self):
        r = parse_reply({"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "a", "function": {"name": "read_log", "arguments": "{oops"}},
            {"id": "b", "function": {"name": "read_log", "arguments": "[1]"}},
            {"id": "c", "function": {"name": "read_log", "arguments": "{\"file\": \"x\"}"}}]}}]})
        self.assertEqual([c.args for c in r.calls], [None, None, {"file": "x"}])


if __name__ == "__main__":
    unittest.main()


class Thinking(unittest.TestCase):
    def test_think_tags_are_split_from_the_report(self):
        from fletch.model import split_thinking
        self.assertEqual(split_thinking("<think>hmm\nVerdict: benign?</think>\nVerdict: malicious"),
                         ("Verdict: malicious", "hmm\nVerdict: benign?"))
        self.assertEqual(split_thinking("planning...</think>Summary: x"), ("Summary: x", "planning..."))
        self.assertEqual(split_thinking("Summary: x"), ("Summary: x", ""))
