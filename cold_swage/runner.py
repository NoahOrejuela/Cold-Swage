"""One run: a sequence of stages, one skill each. Within a stage the prompt and tools are frozen; between stages the
model may draw another skill from the quiver through `handoff`, which code checks before it takes effect."""

from __future__ import annotations

import datetime
import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .audit import Audit
from .model import ModelError, Reply
from .policy import Quiver
from .skills import Skill, render
from .tools import Registry, ToolError

MAX_CALLS_PER_TURN = 4
STALL_FAILURES = 3  # failed calls in a row that count as the stage stalling
MAX_EVIDENCE = 12
MIN_QUOTE, MAX_QUOTE = 8, 300
FINAL_GRACE = 120.0  # seconds the final report may take once limits are reached
OMITTED = "[earlier observation omitted to save context; call the tool again if you still need it]"
IOC = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b|\b(?:[a-fA-F0-9]{64}|[a-fA-F0-9]{40}|[a-fA-F0-9]{32})\b")
VERDICTS = ("malicious", "suspicious", "benign", "unknown")

HANDOFF = {"type": "function", "function": {
    "name": "handoff",
    "description": ("End this stage and continue with another skill from the list. Every evidence quote and the "
                    "cite must be copied exactly from tool output. The cite must contain one of the next skill's "
                    "triggers. To finish instead, write your final report without calling any tool."),
    "parameters": {"type": "object", "required": ["summary", "evidence", "next_skill", "cite"], "properties": {
        "summary": {"type": "string", "description": "what this stage established, in one or two sentences"},
        "evidence": {"type": "array", "description": f"up to {MAX_EVIDENCE} items worth carrying forward",
                     "items": {"type": "object", "required": ["quote"], "properties": {
                         "quote": {"type": "string", "description": "exact text from tool output"},
                         "note": {"type": "string", "description": "why it matters"}}}},
        "next_skill": {"type": "string", "description": "a skill name from the list"},
        "cite": {"type": "string", "description": "the exact evidence line that calls for that skill"},
        "open_questions": {"type": "array", "items": {"type": "string"}}}}}}


@dataclass
class Stage:
    skill: str
    events: list[dict] = field(default_factory=list)  # {"kind": call|result|bad|stall|handoff|refused|report, ...}
    steps: int = 0
    stalled: bool = False
    end: str = ""  # report | handoff | limit | error


@dataclass
class Run:
    task: str
    temperament: str
    quiver: list[str]
    reason: str = ""
    stages: list[Stage] = field(default_factory=list)
    ledger: list[dict] = field(default_factory=list)  # verified evidence carried between stages
    summaries: list[str] = field(default_factory=list)
    final: str = ""
    verdict: str = ""
    missing_sections: list[str] = field(default_factory=list)
    ungrounded: list[str] = field(default_factory=list)  # indicators in the report that no tool returned
    refused_handoffs: int = 0
    tool_errors: int = 0
    dropped: int = 0
    tokens_out: int = 0
    largest_prompt: int = 0
    error: str = ""
    observations: list[str] = field(default_factory=list)  # every tool output, whole: what quotes are checked against

    def skills_used(self) -> list[str]:
        return [s.skill for s in self.stages]


def _norm(text: str) -> str:
    return " ".join(str(text).split()).lower()


def grounded(text: str, observations: list[str]) -> bool:
    """Exact text, compared with whitespace collapsed and case folded: small models re-space and re-case quotes."""
    t = _norm(text)
    return bool(t) and any(t in _norm(o) for o in observations)


def read_verdict(report: str) -> str:
    for line in report.splitlines():
        m = re.match(r"\s*(?:#+\s*)?\**verdict\**\s*:?\**\s*(\w+)", line, re.I)
        if m and m.group(1).lower() in VERDICTS:
            return m.group(1).lower()
    return ""


def has_section(report: str, name: str) -> bool:
    return bool(re.search(rf"^\s*(?:#+\s*)?\**{re.escape(name)}\**\s*:?", report, re.I | re.M))


def fit(messages: list[dict], budget: int, keep: int = 2) -> None:
    """Keep the stage's conversation inside `budget` characters by replacing the oldest observations with a note."""
    def size(m):
        return len(str(m.get("content") or "")) + len(json.dumps(m.get("tool_calls") or ""))
    total = sum(map(size, messages))
    if total <= budget:
        return
    results = [i for i, m in enumerate(messages) if m["role"] == "tool" and m["content"] != OMITTED]
    for i in results[:-keep]:
        if total <= int(budget * 0.7):  # trim with headroom so the next turns only append (server prefix reuse)
            break
        total -= size(messages[i]) - len(OMITTED)
        messages[i] = {**messages[i], "content": OMITTED}


class Runner:
    def __init__(self, *, model, registry: Registry, skills: dict[str, Skill], quiver: Quiver, core: str,
                 audit: Audit | None = None, reason: str = "", context_chars: int = 48_000):
        self.model, self.registry, self.skills, self.quiver = model, registry, skills, quiver
        self.core, self.audit, self.reason, self.budget = core.strip(), audit, reason, context_chars
        self.temperament = registry.temperament
        self.steps_left = 0
        registry.on_call = lambda rec: self.log("tool", **rec)
        if self.temperament.requires_reason and not reason.strip():
            raise ValueError(f"temperament {self.temperament.name} requires a reason (--reason)")

    # -- audit ---------------------------------------------------------------------------------------------------
    def log(self, kind: str, **fields) -> None:
        if self.audit:
            self.audit.write(kind, **fields)

    # -- prompt --------------------------------------------------------------------------------------------------
    def drawable(self, run: Run) -> list[Skill]:
        used = set(run.skills_used())
        return [s for s in self.quiver.skills.values() if s.name not in used and s.kind != "router"]

    def can_hand_off(self, run: Run) -> bool:
        return len(run.stages) < self.temperament.max_stages and bool(self.drawable(run))

    def system(self, skill: Skill, run: Run) -> str:
        parts = [self.core]
        if self.temperament.stance:
            parts.append(f"# Temperament: {self.temperament.name}\n{self.temperament.stance}")
        parts.append(render(skill, self.skills))
        if self.can_hand_off(run):
            lines = [f"- {s.name}: {s.description}" + (f" (triggers: {', '.join(s.triggers)})" if s.triggers else "")
                     for s in self.drawable(run)]
            parts.append("# Skills you can hand off to (call handoff, citing an evidence line with a trigger)\n"
                         + "\n".join(lines))
        else:
            parts.append("# This is the last stage: finish with your final report.")
        if self.reason:
            parts.append(f"# Operator's reason for this run\n{self.reason}")
        return "\n\n".join(parts)

    def user(self, run: Run) -> str:
        if not run.ledger and not run.summaries:
            return run.task
        out = [run.task, "", "# Handoff ledger (every quote was checked against tool output)"]
        out += [f"Stage {i} ({s}): {text}" for i, (s, text) in enumerate(zip(run.skills_used(), run.summaries), 1)]
        if run.ledger:
            out.append("Evidence:")
            out += [f'- "{e["quote"]}"' + (f" ({e['note']})" if e.get("note") else "") for e in run.ledger]
        return "\n".join(out)

    # -- checkpoint ----------------------------------------------------------------------------------------------
    def check_handoff(self, args, run: Run, stage: Stage, skill: Skill) -> tuple[Skill | None, str, list[dict]]:
        """(next skill, error, evidence). An error is written for the model to read and fix."""
        if not isinstance(args, dict):
            return None, "handoff arguments must be a JSON object", []
        name = str(args.get("next_skill") or "").strip()
        nxt = self.quiver.skills.get(name)
        if nxt is None or nxt.kind == "router":
            options = ", ".join(s.name for s in self.drawable(run)) or "none"
            return None, f"'{name}' is not a skill you can hand off to. Options: {options}", []
        if name in run.skills_used():
            return None, f"'{name}' was already used in this run; pick another or write your final report", []
        if not self.can_hand_off(run):
            return None, "no stages left: write your final report now", []
        evidence = args.get("evidence") or []
        if not isinstance(evidence, list) or len(evidence) > MAX_EVIDENCE:
            return None, f"evidence must be a list of at most {MAX_EVIDENCE} items", []
        kept = []
        for i, e in enumerate(evidence, 1):
            quote = e.get("quote") if isinstance(e, dict) else e
            note = e.get("note", "") if isinstance(e, dict) else ""
            if not isinstance(quote, str) or not MIN_QUOTE <= len(quote.strip()) <= MAX_QUOTE:
                return None, f"evidence {i}: a quote must be {MIN_QUOTE}-{MAX_QUOTE} characters of tool output", []
            if not grounded(quote, run.observations):
                return None, f"evidence {i}: this quote does not appear in any tool output. Copy it exactly.", []
            kept.append({"quote": quote.strip(), "note": str(note)[:200]})
        cite = str(args.get("cite") or "")
        if stage.stalled and name == skill.fallback:
            return nxt, "", kept  # the operator named this fallback; no trigger citation needed
        if not grounded(cite, run.observations):
            return None, "cite: this line does not appear in any tool output. Copy the evidence line exactly.", []
        if not nxt.matches(cite):
            return None, (f"cite: the line contains none of {name}'s triggers ({', '.join(nxt.triggers)}). "
                          "Cite a line that does, or choose another skill."), []
        return nxt, "", kept

    # -- one stage -----------------------------------------------------------------------------------------------
    def ask(self, run: Run, messages: list[dict], tools, until: float) -> Reply | None:
        fit(messages, self.budget)
        self.model.until = until
        try:
            reply = self.model.chat(messages, tools)
        except ModelError as exc:
            run.error = str(exc)
            return None
        run.tokens_out += reply.tokens_out
        run.largest_prompt = max(run.largest_prompt, reply.tokens_in)
        return reply

    def stage(self, run: Run, skill: Skill, deadline: float) -> tuple[str, Skill | None]:
        stage = Stage(skill.name)
        run.stages.append(stage)
        visible = frozenset((self.registry.base() | set(skill.tools)) & self.quiver.ceiling)
        tools = self.registry.schemas(visible) + ([HANDOFF] if self.can_hand_off(run) else [])
        messages = [{"role": "system", "content": self.system(skill, run)}, {"role": "user", "content": self.user(run)}]
        self.log("stage", skill=skill.name, number=len(run.stages), tools=sorted(visible))
        fails, shown_cap = 0, max(2000, self.budget // 6)
        while self.steps_left > 0 and time.monotonic() < deadline:
            reply = self.ask(run, messages, tools, deadline)
            if reply is None:
                stage.end = "error"
                return "error", None
            self.steps_left -= 1
            stage.steps += 1
            messages.append(reply.message())
            if not reply.calls:
                if reply.text.strip():
                    stage.end = "report"
                    run.final = reply.text.strip()
                    return "report", None
                stage.events.append({"kind": "bad", "text": "empty reply"})
                messages.append({"role": "user", "content": "[harness] Your reply was empty. Call a tool, hand off, "
                                                            "or write your final report."})
                continue
            for i, c in enumerate(reply.calls):
                if i >= MAX_CALLS_PER_TURN:
                    run.dropped += 1
                    stage.events.append({"kind": "dropped", "name": c.name})
                    messages.append({"role": "tool", "tool_call_id": c.id, "content":
                                     f"[not run: at most {MAX_CALLS_PER_TURN} calls per turn. Call it again.]"})
                    continue
                if c.name == "handoff":  # checked even when not offered, so the model hears why
                    nxt, err, kept = self.check_handoff(c.args, run, stage, skill)
                    if nxt:
                        run.ledger += kept
                        run.summaries.append(str((c.args or {}).get("summary", ""))[:500])
                        stage.events.append({"kind": "handoff", "to": nxt.name, "cite": (c.args or {}).get("cite", "")})
                        self.log("handoff", source=skill.name, to=nxt.name, cite=(c.args or {}).get("cite", ""),
                                 fallback=stage.stalled and nxt.name == skill.fallback)
                        stage.end = "handoff"
                        return "handoff", nxt
                    run.refused_handoffs += 1
                    fails += 1
                    stage.events.append({"kind": "refused", "text": err})
                    self.log("handoff_refused", source=skill.name, to=(c.args or {}).get("next_skill"), why=err)
                    messages.append({"role": "tool", "tool_call_id": c.id, "content": f"[refused] {err}"})
                    continue
                stage.events.append({"kind": "call", "name": c.name, "args": c.args})
                if c.args is None:
                    status, text = "failed", f"the arguments for {c.name} were not a JSON object: {c.raw[:200]}"
                else:
                    try:
                        status, text = self.registry.call(c.name, c.args, visible)
                    except ToolError as exc:
                        status, text = "failed", str(exc)
                if status == "ok":
                    run.observations.append(text)
                    fails = 0
                else:
                    run.tool_errors += 1
                    fails += 1
                stage.events.append({"kind": "result", "status": status, "text": text})
                shown = text if len(text) <= shown_cap else text[:shown_cap] + "\n[... cut: narrow the query]"
                messages.append({"role": "tool", "tool_call_id": c.id, "content": shown})
            if fails >= STALL_FAILURES and not stage.stalled:
                stage.stalled = True
                fb = skill.fallback if skill.fallback in self.quiver.skills and self.can_hand_off(run) else ""
                note = (f"[harness] This stage has stalled: {fails} calls in a row failed. "
                        + (f"Hand off to the fallback skill {fb} (no cite needed), carrying the evidence you have. "
                           if fb else "Write your final report with what you have. ")
                        + "Say in your report where you stopped.")
                stage.events.append({"kind": "stall", "text": note})
                self.log("stall", skill=skill.name, fallback=fb)
                messages.append({"role": "user", "content": note})
        stage.end = "limit"
        messages.append({"role": "user", "content": "[harness] The run's step or time limit is reached. Write your "
                                                    "final report now from the evidence you have, without tools."})
        reply = self.ask(run, messages, None, time.monotonic() + FINAL_GRACE)
        if reply is not None:
            run.final = reply.text.strip()
        return "limit", None

    # -- the run -------------------------------------------------------------------------------------------------
    def run(self, task: str) -> Run:
        t = self.temperament
        run = Run(task, t.name, list(self.quiver.skills), self.reason)
        self.steps_left = t.max_steps
        deadline = time.monotonic() + t.max_seconds
        self.registry.until = deadline
        self.log("run_start", task=task, temperament=t.name, quiver=run.quiver, entry=self.quiver.entry,
                 ceiling=sorted(self.quiver.ceiling), reason=self.reason)
        skill = self.quiver.skills[self.quiver.entry]
        try:
            while True:
                outcome, nxt = self.stage(run, skill, deadline)
                if outcome != "handoff":
                    break
                skill = nxt
        finally:
            self.registry.until = None
            self.model.until = None
        last = self.skills[run.stages[-1].skill]
        run.verdict = read_verdict(run.final)
        run.missing_sections = [s for s in last.report_sections if not has_section(run.final, s)]
        seen = {i.lower() for text in run.observations + [task] for i in IOC.findall(text)}  # whole indicators:
        run.ungrounded = sorted({i for i in IOC.findall(run.final) if i.lower() not in seen})  # 10.0.0.1 is not 10.0.0.12
        self.log("run_end", skills=run.skills_used(), verdict=run.verdict, missing_sections=run.missing_sections,
                 ungrounded=run.ungrounded, error=run.error, refused_handoffs=run.refused_handoffs)
        return run


def save(run: Run, state: Path) -> Path:
    runs = Path(state) / "runs"
    runs.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = runs / f"{stamp}-{run.temperament}.json"
    n = 1
    while path.exists():
        path = runs / f"{stamp}-{run.temperament}-{n}.json"
        n += 1
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(asdict(run), f, indent=1, ensure_ascii=False, default=str)
    return path
