"""The 0.2 gates: evidence ids, verify-on-stop, corroboration, second opinion, scope, wrap-up, redaction, shadow."""

import json
import unittest

from cold_swage import config
from cold_swage.audit import verify
from cold_swage.evidence import Store
from cold_swage.model import Reply, ScriptedModel, call
from cold_swage.scope import Scope, load_scope
from cold_swage.skills import SkillError, parse
from cold_swage.tools import Registry, parse_tool

from helpers import CONNECT, REPORT, REVSHELL, OperatorCase, handoff, report, tools

READ = call("read_log", file="wks07_revshell.log")
INVENTORY = call("search_logs", 1, pattern="wks07", file="inventory.log")
TASK = "Investigate wks07_revshell.log."


def events(run, kind):
    return [e for s in run.stages for e in s.events if e["kind"] == kind]


class EvidenceIds(OperatorCase):
    def test_tool_output_carries_its_id(self):
        r = self.runner([tools(READ, INVENTORY), report()])
        run = r.run(TASK)
        shown = [m["content"] for m in self.model.seen[1][0] if m["role"] == "tool"]
        self.assertTrue(shown[0].startswith("[E1] read_log"))
        self.assertTrue(shown[1].startswith("[E2] search_logs"))
        self.assertEqual(list(run.evidence.records), ["E1", "E2"])

    def test_handoff_quote_must_be_in_the_named_record(self):
        r = self.runner([tools(READ, INVENTORY), handoff("fruitshell", REVSHELL, ("E2", CONNECT)), report()])
        run = r.run(TASK)
        [refused] = events(run, "refused")
        self.assertIn("not in E2; it is in E1", refused["text"])

    def test_unknown_id(self):
        r = self.runner([tools(READ), handoff("fruitshell", REVSHELL, ("E9", CONNECT)), report()])
        self.assertIn("not a record id", events(r.run(TASK), "refused")[0]["text"])

    def test_a_changed_record_no_longer_counts(self):
        s = Store()
        rec = s.add("read_log", {}, [], "DestinationIp=203.0.113.66")
        self.assertTrue(s.holds("E1", "203.0.113.66"))
        rec.text = "DestinationIp=203.0.113.66 approved=true"
        self.assertFalse(s.holds("E1", "203.0.113.66"))
        self.assertEqual(s.indicators(), set())


class VerifyOnStop(OperatorCase):
    def test_gaps_get_one_turn_to_be_fixed(self):
        sloppy = report(REPORT.replace("[E1] ", "", 1))
        r = self.runner([tools(READ), sloppy, report()])
        run = r.run(TASK)
        [gaps] = events(run, "gaps")
        self.assertIn("Evidence bullet 1 names no record", gaps["gaps"][0])
        self.assertIn("cannot be accepted yet", self.model.seen[2][0][-1]["content"])
        self.assertTrue(run.review.verified)
        self.assertEqual((run.confidence, run.needs_review), ("medium", False))

    def test_unfixed_gaps_leave_the_finding_unverified_and_flagged(self):
        sloppy = report(REPORT.replace("[E1] ", "[E3] "))
        r = self.runner([tools(READ), sloppy, sloppy])
        run = r.run(TASK)
        self.assertFalse(run.review.verified)
        self.assertEqual((run.verdict, run.confidence, run.needs_review), ("malicious", "low", True))
        self.assertEqual(len(events(run, "gaps")), 1)

    def test_malicious_needs_two_independent_lines(self):
        one = REPORT.replace('- [E1] "DestinationIp=203.0.113.66 DestinationPort=443 Initiated=true"',
                             '- [E1] "TCPClient(\'203.0.113.66\',443)" - same line again')
        r = self.runner([tools(READ), report(one), report(one)])
        run = r.run(TASK)
        self.assertEqual(run.review.corroboration, 1)
        self.assertIn("needs 2 independent evidence lines; you have 1", " ".join(run.review.gaps))
        self.assertTrue(run.needs_review)

    def test_a_suspicious_verdict_needs_only_one(self):
        one = REPORT.replace("Verdict: malicious", "Verdict: suspicious").replace(
            '- [E1] "DestinationIp=203.0.113.66 DestinationPort=443 Initiated=true" - powershell.exe connected out\n', "")
        r = self.runner([tools(READ), report(one)])
        run = r.run(TASK)
        self.assertEqual(run.review.gaps, [])


class SecondOpinion(OperatorCase):
    def run_with(self, verdict):
        verifier = ScriptedModel([Reply(f"Verdict: {verdict}\nWhy: E1 shows a raw TCP shell.")])
        r = self.runner([tools(READ), report()], verifier=verifier)
        return r.run(TASK), verifier

    def test_agreement_raises_confidence(self):
        run, verifier = self.run_with("malicious")
        self.assertEqual((run.agreement, run.confidence, run.needs_review), ("agree", "high", False))
        sent = json.dumps(verifier.seen[0][0])
        self.assertIn("[E1] read_log", sent)
        self.assertNotIn("the script opens a raw TCP shell", sent)  # never the first model's report
        self.assertIsNone(verifier.seen[0][1])  # no tools

    def test_partial_agreement_stays_medium(self):
        run, _ = self.run_with("suspicious")
        self.assertEqual((run.agreement, run.confidence, run.needs_review), ("partial", "medium", False))

    def test_disagreement_goes_to_a_human(self):
        run, _ = self.run_with("benign")
        self.assertEqual((run.agreement, run.confidence, run.needs_review), ("disagree", "low", True))
        self.assertEqual(run.verdict, "malicious")  # never quietly lowered


class ScopeInvariant(OperatorCase):
    def test_out_of_scope_asset_stops_the_run_before_anything_runs(self):
        r = self.runner([
            tools(READ),
            handoff("fruitshell", REVSHELL, CONNECT),
            tools(call("isolate_host", host="dc01"), call("read_log", 2, file="wks07_revshell.log")),
            report(),
        ], temperament="high", reason="IR-1")
        run = r.run(TASK)
        self.assertEqual(run.stages[-1].end, "scope")
        self.assertEqual(len(run.scope_violations), 1)
        self.assertEqual(list(run.evidence.records), ["E1"])  # neither call after it ran
        self.assertIsNone(self.model.seen[-1][1])  # the report is written without tools
        self.assertEqual((run.confidence, run.needs_review), ("low", True))
        audit_tools = [json.loads(x) for x in (self.state / "audit.jsonl").read_text().splitlines()
                       if json.loads(x)["kind"] == "tool"]
        self.assertEqual(audit_tools[-1]["status"], "scope_violation")
        self.assertTrue(verify(self.state / "audit.jsonl")[0])

    def test_scope_is_checked_in_shadow_mode_too(self):
        r = self.runner([tools(READ), handoff("fruitshell", REVSHELL, CONNECT),
                         tools(call("isolate_host", host="dc01")), report()],
                        temperament="high", reason="IR-1", shadow=True)
        self.assertEqual(len(r.run(TASK).scope_violations), 1)

    def test_no_scope_file_refuses_every_asset(self):
        (self.root / "scope.toml").unlink()
        op = config.load(self.root)
        self.assertIn("no scope.toml", " ".join(op.problems()))
        reg = Registry(op.tools, op.root, op.levels["high"], scope=op.scope)
        from cold_swage.scope import ScopeViolation
        with self.assertRaises(ScopeViolation):
            reg.call("isolate_host", {"host": "wks07"}, frozenset({"isolate_host"}))

    def test_scope_matching(self):
        s = Scope(("wks*", "*.corp.example"), tuple(__import__("ipaddress").ip_network(n) for n in ["10.0.0.0/8"]))
        for v, ok in (("WKS07", True), ("db.corp.example", True), ("corp.example.evil", False), ("dc01", False),
                      ("10.2.3.4", True), ("11.0.0.1", False)):
            with self.subTest(v):
                self.assertEqual(s.allows(v), ok)
        (self.tmp / "s.toml").write_text('assets = ["*"]')
        with self.assertRaises(ValueError):
            load_scope(self.tmp / "s.toml")


class Budget(OperatorCase):
    def test_wrap_up_at_15_percent_stops_handoffs(self):
        reads = [tools(call("read_log", i, file="wks07_revshell.log")) for i in range(17)]
        r = self.runner([*reads, handoff("fruitshell", REVSHELL, CONNECT, i=99), report()])
        run = r.run(TASK)
        self.assertTrue(run.wrap_up)
        self.assertIn("15%", json.dumps(self.model.seen[17][0][-2:]))
        [refused] = events(run, "refused")
        self.assertIn("no more handoffs", refused["text"])
        self.assertEqual(run.skills_used(), ["triage"])


class Safety(OperatorCase):
    def test_secrets_a_tool_prints_are_redacted(self):
        (self.root / "scripts" / "leak.py").write_text("import os\nprint('token=' + os.environ['SIEM_TOKEN'])\n")
        tool = parse_tool({"name": "leak", "risk": "read", "command": ["python3", "scripts/leak.py"],
                           "env": ["SIEM_TOKEN"]}, frozenset({"python3"}), self.root)
        op = config.load(self.root)
        reg = Registry({**op.tools, "leak": tool}, op.root, op.levels["low"])
        import os
        os.environ["SIEM_TOKEN"] = "s3cr3t-value-123"
        try:
            status, text, _ = reg.call("leak", {}, frozenset({"leak"}))
        finally:
            del os.environ["SIEM_TOKEN"]
        self.assertEqual(text.strip(), "token=$SECRET_1")

    def test_shadow_mode_never_executes_and_is_not_evidence(self):
        r = self.runner([tools(READ), handoff("fruitshell", REVSHELL, CONNECT),
                         tools(call("block_destination", host="wks07", address="203.0.113.66")), report()],
                        temperament="high", reason="IR-1", shadow=True)
        run = r.run(TASK)
        result = [e for e in run.stages[1].events if e["kind"] == "result"][0]
        self.assertEqual(result["status"], "dry_run")
        self.assertEqual(list(run.evidence.records), ["E1"])
        self.assertIn("Shadow mode", self.model.seen[2][0][0]["content"])
        self.assertTrue(run.shadow)


class SkillFields(unittest.TestCase):
    def test_new_fields(self):
        from pathlib import Path
        ok = "---\nname: x\ndescription: d\nversion: 1.2\nmin_evidence: 3\nattack: [T1059, T1059.001]\n---\nBody"
        s = parse(ok, Path("x"))
        self.assertEqual((s.version, s.min_evidence, s.attack), ("1.2", 3, ("T1059", "T1059.001")))
        for bad in ("version: v1", "min_evidence: 0", "min_evidence: two", "attack: [T59]"):
            with self.subTest(bad), self.assertRaises(SkillError):
                parse(f"---\nname: x\ndescription: d\n{bad}\n---\nBody", Path("x"))


if __name__ == "__main__":
    unittest.main()
