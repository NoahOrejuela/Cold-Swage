# Cold Swage design

Cold Swage is a defensive-security harness for self-hosted models (GLM, quantized DeepSeek, anything behind an
OpenAI-compatible server), rebuilt from Cold Weld around **skills**. A skill is one folder holding one procedure:
when to use it, the steps, the tools it needs, and how its report must look. The harness is a small, fixed core
that decides which skills a run may use and enforces every boundary in code.

Swaging is cold-forming metal through interchangeable dies. The core is the press; skills are the dies.

## Principles

1. **The operator decides; the model chooses inside that decision.** Which skills a run may use, which tools exist,
   and how aggressive it may be are fixed before the run starts. Nothing during a run can widen them.
2. **Log text is attacker-controlled.** Anything the model reads from evidence can try to steer it. Every place
   where the model's choice changes what it can do is checked by code against limits the operator set.
3. **Small prompts for small models.** A stage carries the core rules and one skill, not every procedure.
4. **Deterministic checks, no model judge.** Grounding, required sections, checkpoint rules: all plain code.
5. **Standard library only.** Python 3.11+, vendorable into air-gapped environments.

## Skills

```
operator/skills/fruitshell/
  SKILL.md     frontmatter + the procedure (operator-owned)
  notes.md     optional short rules appended to the body (the future improver's only write surface)
```

`SKILL.md` starts with frontmatter in a strict subset of YAML: one `key: value` per line, values are a scalar or a
`[list]`. Indentation, nesting, anchors and multi-line values are refused rather than interpreted, so no YAML
parser is needed and none can be tricked. `name` and `description` match Anthropic's SKILL.md format, so a skill
folder stays readable by other runtimes.

| Key | Meaning |
|---|---|
| `name` | Must equal the folder name. `a-z`, digits, `-`. |
| `description` | One line: what it is for. Shown in the quiver index. |
| `kind` | `procedure` (default), `router` (the first stage: reads evidence, picks a procedure), `method` (a short analysis method other skills include with `uses`; never drawn on its own). |
| `triggers` | Evidence markers. A checkpoint draw of this skill must cite an evidence line containing one. |
| `tools` | Operator tool names this skill needs. It never defines tools. |
| `min_temperament` | Lowest temperament at which the skill may be in a quiver. |
| `fallback` | The skill to switch to when this one stalls. Exempt from the trigger citation. |
| `uses` | Method skills whose text is appended to this one. |
| `report_sections` | Sections the final report must contain when this skill ends the run. |

`cold-swage skills --lint` checks every skill against the tool registry and temperaments: unknown tools, missing
fallbacks, methods with triggers, triggers too short to mean anything, decision-flow branches to missing nodes.

## The quiver: static ceiling

A run's **quiver** is the set of skills it may draw, fixed at start by the operator (`--quiver`, or every skill the
temperament allows). It sets the run's **tool ceiling**: base tools plus every quiver skill's tools, minus any risk
class the temperament does not allow. A tool outside the ceiling does not exist for that run.

Within a stage, the model sees only the base tools and the active skill's tools, inside that ceiling.

## Stages and checkpoint draws

A run is a sequence of stages, at most `max_stages` (default 4). Each stage has exactly one active skill. The first
is the router (`triage`) unless the operator names a starting skill.

Inside a stage the system prompt, skill and tool list are frozen, so the conversation only grows at the end and a
local server can reuse its work on the unchanged prefix.

A stage ends in one of two ways:

- **Final report.** The model replies without a tool call. The run ends.
- **Handoff.** The model calls `handoff` with the evidence it has, a summary, the next skill, and one evidence line
  that justifies it. Code checks, in order:
  1. the next skill is in the quiver, drawable (not a method), and not already used in this run (no ping-pong);
  2. the stage budget is not spent;
  3. every evidence quote appears verbatim in some tool output of this run;
  4. the cited line appears verbatim in tool output and contains one of the next skill's triggers;
     except when the stage has stalled and the next skill is the active skill's `fallback`.

  A failed check comes back to the model as an error it can fix. A passing handoff starts the next stage with a
  **fresh context**: the core rules, the new skill, the task, and the verified evidence ledger. Raw observations stay
  in the run record and still count for later citation checks.

A stage **stalls** after three failed tool calls in a row. The harness interrupts once and names the fallback.

### Why not free swapping

Free swapping (the model loads and unloads skills whenever it likes) was weighed and kept out of the core:

- quantized models switch too early, oscillate, or never switch;
- attacker text could steer which skill is loaded, and so which tools are visible;
- every swap changes the prompt and tool list, so the server rereads the whole conversation;
- a verdict produced across many swaps cannot be credited to one skill by bench or the improver;
- unloaded instructions are still referenced by the model after they are gone.

Pure static (one skill chosen before any evidence is read) fails real incidents that cross families (web shell,
then reverse shell, then credential dump) and forces a choice before evidence exists. Checkpoint draws keep the
static guarantees inside each stage and allow movement between stages under code checks. The quiver bounds what an
attacker can reach: at worst, the model moves to another skill the operator already allowed.

Free swapping will exist only as a bench mode, to measure this choice rather than assume it.

## Trust boundaries

| Source | Trusted as |
|---|---|
| `operator/` (core.md, skills, tools.toml, temperament.toml) | Instructions and limits. Written by the operator only. |
| Tool output, logs, alert fields | Evidence. Never instructions. Quotes must match it exactly. |
| The model's handoff | A request, checked by code before it takes effect. |
| Skill packs from GitHub (later) | Instructions, so pinned by full commit SHA and fingerprinted like Cold Weld plugins. |

## Temperament

Unchanged in spirit from Cold Weld. `operator/temperament.toml` sections are levels, lowest first. Each sets the
risk classes it allows (`read`, `change`, `probe`), how each is approved (`auto`, `ask`, `deny`), step and time
limits shared across all stages, a stance added to the prompt, and whether `--reason` is required. With no
terminal, `ask` is a no.

## Audit log

Every run start, stage, handoff (accepted or refused), tool call and decision is one line in `state/audit.jsonl`.
Each line carries the hash of the line before it; `cold-swage audit verify` finds any edit, removal or insertion.

## Roadmap

| PR | Contents |
|---|---|
| 1 (this) | Skill format and lint, quiver, stage runner with checkpoint draws, tool registry, temperament, audit log, OpenAI-compatible client, mock model, starter skills. |
| 2 | Bench: graded scenarios with `expect.verdict` and `expect.skills`, chained-incident and injection scenarios, the free-swap comparison mode. |
| 3 | Port the 15 Cold Weld decision flows and 7 playbooks as skills, with a malicious case and benign twin each. |
| 4 | Scope (code or prompt), beacon. |
| 5 | Improver: one edit per round to one skill's `notes.md`, per-skill replay. |
| 6 | Plugins and skill packs from GitHub, MCP over stdio. |
| 7 | Unattended mode (rules may name a starting skill and a quiver), approval queue, canaries, storage, Lebel. |
| later | Fenced-JSON text tool protocol for servers without native tool calls; `doctor`. |
