import json
import re

from fletch import config, report
from fletch.model import Reply, call
from fletch.runner import save

from helpers import CONNECT, REPORT, REVSHELL, OperatorCase, handoff, tools

GOOD = {
    "summary": "A PowerShell reverse shell ran on wks07 and connected to 203.0.113.66 [R1:E1]. "
               "Finance data may be affected [A:impact].",
    "analysis": "- The script opened a TCP client to the attacker \"Net.Sockets.TCPClient('203.0.113.66',443)\" [R1:E1].\n"
                "- The connection was initiated by the host [R1:E1].",
    "root_cause": "Hypothesis: a user ran a malicious script; the process tree would confirm it [R1:E1].",
    "recommendations": "- [change] Block 203.0.113.66 for all hosts [R1:E1].\n- Lessons: proxy logs were missing [A:lessons].",
}


class DraftModel:
    """Writes the section asked for; `bad` adds an uncited claim and an invented address on the first try."""

    def __init__(self, bad_first=False, always_bad=False):
        self.bad_first, self.always_bad, self.calls, self.until, self.name = bad_first, always_bad, [], None, "draft-model"

    def chat(self, messages, tools):
        self.calls.append(messages)
        key = next(k for k, (h, _) in report.SECTIONS.items() if f"Section: {h}" in messages[0]["content"])
        repair = len(messages) > 2
        if self.always_bad or (self.bad_first and not repair):
            return Reply(GOOD[key] + "\nThe attacker also used 198.51.100.99 from a second botnet.")
        return Reply(GOOD[key])


class ReportCase(OperatorCase):
    def setUp(self):
        super().setUp()
        r = self.runner([
            tools(call("read_log", file="wks07_revshell.log")),
            handoff("fruitshell", REVSHELL, CONNECT),
            tools(call("block_destination", host="wks07", address="203.0.113.66")),
            Reply(REPORT),
        ], temperament="high", reason="IR-77", approve=lambda tool, args: True)
        self.run_ = r.run("A PowerShell script ran on wks07. Investigate wks07_revshell.log.")
        self.record = save(self.run_, self.state, r.skills)
        self.case = self.tmp / "case.toml"
        text = report.init_case([str(self.record)])
        text = text.replace('id = ""', 'id = "IR-77"').replace('impact = ""', 'impact = "Finance share at risk"')
        text = text.replace('lessons = ""', 'lessons = "Proxy logs were missing"')
        self.case.write_text(text)
        self.op = config.load(self.root)

    def build(self, model=None, **kw):
        return report.build(self.case, self.op, model=model, state=self.state, **kw)


class Facts(ReportCase):
    def test_facts_are_built_by_code(self):
        md, rec = self.build()
        self.assertIn("# Incident report: A PowerShell script ran on wks07", md)
        self.assertIn("| Incident | IR-77 |", md)
        self.assertIn("- wks07", md)  # an asset: matches scope.toml and was a scope-checked argument
        self.assertIn("203.0.113.66", rec["facts"]["indicators"])
        self.assertEqual([list(x) for x in rec["facts"]["attack"]], [["T1059.001", "fruitshell"], ["T1095", "fruitshell"]])
        self.assertTrue(any("block_destination" in x for x in rec["facts"]["executed"]))
        self.assertTrue(any(x.startswith("[change] block 203.0.113.66") for x in rec["facts"]["recommended"]))
        self.assertIn("Finance share at risk [A:impact]", md)
        self.assertIn("evidence records: all intact", md)
        self.assertIn("chain intact", md)
        self.assertIn("**[R1:E1]**", md)
        self.assertIn("## Timeline", md)
        self.assertRegex(md, r"\| 2026-11-28 15:20:\d\dZ \|")

    def test_without_a_model_the_narrative_is_left_to_the_analyst(self):
        md, rec = self.build()
        self.assertEqual({d["source"] for d in rec["drafts"].values()}, {"placeholder"})
        self.assertIn(report.PLACEHOLDER, md)
        self.assertIn("left for the analyst", md)

    def test_changed_evidence_is_reported(self):
        data = json.loads(self.record.read_text())
        data["evidence"]["records"]["E1"]["text"] += "\nextra line"
        self.record.write_text(json.dumps(data))
        md, _ = self.build()
        self.assertIn("CHANGED since recording: R1:E1", md)


class Drafting(ReportCase):
    def test_a_cited_draft_is_verified(self):
        m = DraftModel()
        md, rec = self.build(m)
        self.assertTrue(all(not d["gaps"] for d in rec["drafts"].values()), rec["drafts"])
        self.assertNotIn("UNVERIFIED", md)
        self.assertIn("every statement cited", md)
        self.assertEqual(len(m.calls), 4)  # one call per section, no repair needed
        sent = m.calls[0][1]["content"]
        self.assertIn("[A:impact] Finance share at risk", sent)
        self.assertNotIn("[A:actions]", sent)  # unanswered questions are not citable

    def test_an_unsupported_draft_gets_one_repair(self):
        m = DraftModel(bad_first=True)
        _, rec = self.build(m)
        self.assertTrue(all(not d["gaps"] for d in rec["drafts"].values()))
        self.assertEqual(len(m.calls), 8)
        self.assertIn("198.51.100.99", m.calls[1][-1]["content"])  # the repair names the problem

    def test_a_draft_that_stays_unsupported_is_marked(self):
        md, rec = self.build(DraftModel(always_bad=True))
        self.assertIn("UNVERIFIED DRAFT", md)
        gaps = rec["drafts"]["summary"]["gaps"]
        self.assertTrue(any("198.51.100.99" in g for g in gaps))
        self.assertTrue(any("no citation" in g for g in gaps))

    def test_checks(self):
        case = report.Case.load(self.case)
        facts = report.build_facts(case, self.op)
        ok = "The host connected out [R1:E1]."
        self.assertEqual(report.check_draft(ok, case, facts), [])
        bad = report.check_draft('It ran "TCPClient to 10.9.9.9 everywhere" [R1:E1]. See [R1:E9] and [A:actions].',
                                 case, facts)
        text = "\n".join(bad)
        for expected in ("[R1:E9] is not a record", "[A:actions] is not", "10.9.9.9", "quote not in R1:E1"):
            self.assertIn(expected, text)


class Guidance(ReportCase):
    def test_interactive_accept_write_and_redraft(self):
        answers = iter(["a",                                  # summary: accept
                        "w", "The analyst's own analysis.", ".",  # analysis: write
                        "r", "Mention the proxy gap.", "a",   # root cause: redraft with guidance, then accept
                        "s"])                                 # recommendations: leave for later
        m = DraftModel()
        md, rec = self.build(m, interactive=True, ask=lambda prompt="": next(answers), say=lambda s: None)
        d = rec["drafts"]
        self.assertTrue(d["summary"]["approved"])
        self.assertEqual((d["analysis"]["source"], d["analysis"]["text"]), ("analyst", "The analyst's own analysis."))
        self.assertIn("Analyst guidance for this section: Mention the proxy gap.", m.calls[-1][0]["content"])
        self.assertEqual(d["recommendations"]["source"], "placeholder")
        self.assertIn("accepted by the analyst", md)
        self.assertIn("written by the analyst", md)

    def test_case_file_mistakes(self):
        self.case.write_text(self.case.read_text().replace("[analyst]", "[analyst]\nmood = \"x\""))
        with self.assertRaises(ValueError):
            report.Case.load(self.case)
        self.case.write_text('runs = []\n')
        with self.assertRaises(ValueError):
            report.Case.load(self.case)


class Cli(ReportCase):
    def test_init_and_build_without_a_model(self):
        import contextlib
        import io
        from fletch.cli import main
        out = self.tmp / "c2.toml"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["--operator", str(self.root), "--state", str(self.state), "report", "init",
                                   str(self.record), "--out", str(out)]), 0)
            self.assertEqual(main(["--operator", str(self.root), "--state", str(self.state), "report", "build",
                                   str(out), "--no-model"]), 0)
        md = out.with_suffix(".report.md")
        self.assertTrue(md.is_file())
        self.assertTrue(md.with_suffix(".json").is_file())
        self.assertIn("## Appendix A: evidence records", md.read_text())
