"""Scope as a code invariant: the assets a run may act on, checked before every tool call that names one.
Fail-closed: with no scope.toml, any tool argument marked `scope = true` is refused."""

from __future__ import annotations

import fnmatch
import ipaddress
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

NAME_GLOB = re.compile(r"[A-Za-z0-9*?.\-]+")


class ScopeViolation(Exception):
    """A call named an asset outside the scope. Never retried: the run ends and a human reviews it."""


@dataclass(frozen=True)
class Scope:
    names: tuple[str, ...]  # host-name globs, compared case-insensitively
    nets: tuple  # ipaddress networks

    def allows(self, value: str) -> bool:
        try:
            ip = ipaddress.ip_address(value)
        except ValueError:
            v = value.lower()
            return any(fnmatch.fnmatchcase(v, g) for g in self.names)
        return any(ip in n for n in self.nets)


def load_scope(path: str | Path) -> Scope | None:
    path = Path(path)
    if not path.is_file():
        return None
    with open(path, "rb") as f:
        data = tomllib.load(f)
    unknown = set(data) - {"assets"}
    if unknown:
        raise ValueError(f"{path}: unknown keys {sorted(unknown)}")
    names, nets = [], []
    for entry in data.get("assets", []):
        entry = str(entry).strip()
        try:
            nets.append(ipaddress.ip_network(entry, strict=False))
            continue
        except ValueError:
            pass
        if not NAME_GLOB.fullmatch(entry) or not entry.strip("*?."):
            raise ValueError(f"{path}: '{entry}' is neither a network nor a host-name pattern (a bare '*' is refused)")
        names.append(entry.lower())
    return Scope(tuple(names), tuple(nets))
