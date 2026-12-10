"""Loading an operator folder into what a run needs, with every mistake reported before a run starts."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import skills as sk
from .policy import Temperament, load_temperaments
from .scope import Scope, load_scope
from .tools import Tool, load_tools


@dataclass
class Operator:
    root: Path
    core: str
    tools: dict[str, Tool]
    levels: dict[str, Temperament]  # includes "" for the default level
    skills: dict[str, sk.Skill]
    scope: Scope | None = None  # None: no scope.toml, so every scope-checked argument is refused

    def level_names(self) -> list[str]:
        return [n for n in self.levels if n]

    def problems(self) -> list[str]:
        out = sk.lint(self.skills, set(self.tools), self.level_names())
        if not self.core.strip():
            out.append("core.md is missing or empty")
        if not any(t.base for t in self.tools.values()):
            out.append("tools.toml: no tool has base = true, so a first stage cannot read any evidence")
        scoped = sorted(n for n, t in self.tools.items() if any(a.get("scope") for a in t.args.values()))
        if scoped and self.scope is None:
            out.append(f"no scope.toml: {', '.join(scoped)} name assets and would always be refused")
        from .bench import load_scenarios  # here, not at the top: bench imports this module
        try:
            load_scenarios(self.root / "benchmarks", self.skills)
        except ValueError as exc:
            out.append(str(exc))
        return out


def load(root: str | Path) -> Operator:
    root = Path(root)
    core = root / "core.md"
    return Operator(root=root, core=core.read_text(encoding="utf-8") if core.is_file() else "",
                    tools=load_tools(root / "tools.toml"), levels=load_temperaments(root / "temperament.toml"),
                    skills=sk.load(root / "skills"), scope=load_scope(root / "scope.toml"))
