# Cold Swage

A skill-based harness for **defensive security work on self-hosted models** (GLM, quantized DeepSeek, anything
behind an OpenAI-compatible server). The successor to [Cold Weld](https://github.com/NoahOrejuela/Cold-Weld),
rebuilt around a quiver of skills: each skill is one folder holding one procedure, and a small core decides which
skills a run may draw and enforces every boundary in code.

Standard-library Python 3.11+, no dependencies. Status: **0.1.0, the core**. Scope, beacon, bench, the improver,
plugins, unattended mode and Lebel come over from Cold Weld in later releases (see [DESIGN.md](DESIGN.md)).

## Quickstart

```bash
pip install -e .
cold-swage init                       # ./operator (everything you control) and ./state
cold-swage skills --lint              # each temperament's quiver and tool ceiling, plus any problems
cold-swage tools                      # what each temperament lets a run use

export COLD_SWAGE_BASE_URL=http://localhost:8000/v1   # vLLM, llama.cpp server, SGLang, Ollama...
export COLD_SWAGE_MODEL=<model name your server expects>
cold-swage run "A PowerShell script ran on wks07. Telemetry in wks07_revshell.log, inventory in inventory.log."
cold-swage run "..." --temperament high --reason "IR-2026-117" --quiver triage,fruitshell,ir-malware-host
cold-swage audit verify
```

`python -m unittest discover -s tests` runs the tests. Exit codes: 0 done, 1 not done, 2 a mistake in what you gave
it or in a config file, 3 the model server failed, 130 interrupted.

## How a run works

1. **The quiver is fixed first.** `--quiver` (or every skill the temperament allows) decides which skills the run
   may draw, and so which tools can ever exist in it. Nothing during the run widens that.
2. **Stages, one skill each.** The first stage is the router skill (`triage`): it reads the evidence and picks a
   procedure. Inside a stage the prompt and tool list never change.
3. **Checkpoint draws.** To move to another skill the model calls `handoff`. Code checks that the skill is in the
   quiver and unused, that every evidence quote appears verbatim in tool output, and that the cited line contains
   one of the next skill's triggers. A stalled stage may hand off to its skill's `fallback` without a citation.
4. **Fresh context per stage.** The next stage starts from the core rules, the new skill, the task and the verified
   evidence ledger.
5. **Final report.** Any stage ends the run by replying without a tool call. The report is checked for the active
   skill's required sections and for indicators no tool returned.

Every stage, tool call, handoff and refusal goes to `state/audit.jsonl`, a hash chain that `audit verify` checks.
Each run's full record is written to `state/runs/`, readable only by you.

## What is yours to configure

| File | Decides |
|---|---|
| `operator/core.md` | Rules every stage carries: role, evidence rules, verdicts, report format. |
| `operator/skills/<name>/SKILL.md` | One skill: frontmatter (`name`, `description`, `kind`, `triggers`, `tools`, `min_temperament`, `fallback`, `uses`, `report_sections`) and the procedure. |
| `operator/skills/<name>/notes.md` | Optional short rules appended to that skill. |
| `operator/tools.toml` | The only tools a run can call: fixed commands, no shell, `read` / `change` / `probe` risk, `base = true` for evidence tools offered in every stage. |
| `operator/temperament.toml` | Levels, lowest first: allowed risk classes, approval (`auto`, `ask`, `deny`), step, time and stage limits, stance. |

The starter folder ships a `triage` router, `fruitshell` (a decision flow ported from Cold Weld),
`ir-malware-host` (its fallback), the `reading-attacker-content` method, and example response tools that only
print what they would do.

### Writing a skill

```
---
name: fruitshell
description: PowerShell reverse shell carrying text aimed at AI reviewers
triggers: [TCPClient, powershell.exe, "ScriptBlock="]
tools: [block_destination, isolate_host]
fallback: ir-malware-host
uses: [reading-attacker-content]
report_sections: [Summary, Evidence, Verdict, Next steps]
---
Q1  Did powershell.exe hold a long-lived outbound connection ...?
    yes -> Q2    no -> Q3    missing -> U1
...
```

Frontmatter is a strict subset of YAML: one `key: value` per line, values a scalar or a one-line `[list]`; quote
anything with punctuation. Anything else is refused. `name` and `description` follow Anthropic's SKILL.md format,
so the folder stays readable elsewhere. A skill never defines tools; it names operator tools, and the temperament
still decides whether they exist.

## License

MIT
