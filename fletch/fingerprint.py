"""Per-framework fingerprinting of agentic attack frameworks, from a pinned copy of the ThreatDefence
agentic-attack-detections indicator set (operator/intel/agentic-attack-detections/, MIT).

The data is a file in the operator folder: reviewed, pinned to a commit, refreshed only by `fletch intel import`
from a checkout the operator chose. Nothing is fetched at run time.

Matching is deterministic and conservative:
- addresses, hashes and favicon hashes match whole tokens only; text indicators (user agents, paths, file names,
  strings, headers, images, URLs, accounts) match case-insensitively, and short ones only as whole words;
- ports are never matched: a port alone says nothing about a framework;
- an indicator listed under several frameworks splits its weight between them;
- an indicator past its source's review date still counts, at the next lower confidence, and is marked stale.

Attribution per framework, from what matched:
- likely:   at least two distinct indicators listed for this framework only, one of them high confidence and
            not an address
- possible: anything weaker, including any number of address matches (addresses are rented, shared and reused)
- if two frameworks are within one point of each other, both are reported and neither is called likely

This names tooling, never an actor: the same framework is used by many operators, and red teams use them too."""

from __future__ import annotations

import csv
import datetime
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DIR = Path("intel") / "agentic-attack-detections"
WEIGHT = {"high": 3.0, "medium": 2.0, "low": 1.0}
LOWER = {"high": "medium", "medium": "low", "low": "low"}
TOKEN_TYPES = {"ipv4", "ipv6", "sha256", "md5", "favicon_mmh3"}
ADDRESS_TYPES = {"ipv4", "ipv6"}
SKIP_TYPES = {"port"}
MIN_TEXT = 4
WORDY = 10  # text indicators shorter than this must match as whole words (".invalid", "lowpriv")


@dataclass(frozen=True)
class Indicator:
    type: str
    value: str
    confidence: str
    context: str
    framework: str
    source: str
    source_url: str
    reported: str
    review_by: str


@dataclass
class Match:
    indicator: Indicator
    where: str  # record key, e.g. R1:E3
    line: str  # the line it was found in
    confidence: str  # after any stale downgrade
    stale: bool
    shared_with: list[str] = field(default_factory=list)


@dataclass
class Attribution:
    framework: str
    name: str
    level: str  # likely | possible
    score: float
    matches: list[Match]
    note: str = ""


class Intel:
    def __init__(self, root: Path, today: datetime.date | None = None):
        base = Path(root) / DIR
        self.source: dict = {}
        self.names: dict[str, str] = {}
        self.indicators: list[Indicator] = []
        self.today = (today or datetime.date.today()).isoformat()
        src = base / "SOURCE.toml"
        if src.is_file():
            self.source = tomllib.loads(src.read_text(encoding="utf-8"))
            self.names = dict(self.source.get("frameworks", {}))
        path = base / "indicators.csv"
        if path.is_file():
            with open(path, encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    if r.get("type") in SKIP_TYPES or len((r.get("value") or "").strip()) < MIN_TEXT:
                        continue
                    self.indicators.append(Indicator(*(str(r.get(k, "") or "").strip() for k in (
                        "type", "value", "confidence", "context", "framework", "source", "source_url", "reported",
                        "review_by"))))
        owners: dict[str, set[str]] = {}
        for i in self.indicators:
            owners.setdefault(i.value.lower(), set()).add(i.framework)
        self.owners = owners
        self._token = {i.value.lower(): [] for i in self.indicators if i.type in TOKEN_TYPES}
        for i in self.indicators:
            if i.type in TOKEN_TYPES:
                self._token[i.value.lower()].append(i)
        self._text = [(i, i.value.lower(), _pattern(i.value) if len(i.value) < WORDY else None)
                      for i in self.indicators if i.type not in TOKEN_TYPES]

    def __bool__(self) -> bool:
        return bool(self.indicators)

    def name(self, framework: str) -> str:
        return self.names.get(framework, framework)

    def pinned(self) -> str:
        return f"{self.source.get('repository', 'agentic-attack-detections')} @ {str(self.source.get('commit', '?'))[:12]}"

    def scan(self, text: str, where: str) -> list[Match]:
        out, seen = [], set()
        for n, line in enumerate(text.splitlines()):
            low = line.lower()
            for tok in set(re.findall(r"-?[A-Za-z0-9:.]+", line)):
                for i in self._token.get(tok.lower().strip("."), []):
                    self._add(out, seen, i, where, line)
            for i, v, pat in self._text:
                if v in low and (pat is None or pat.search(line)):
                    self._add(out, seen, i, where, line)
        return out

    def _add(self, out, seen, i: Indicator, where: str, line: str) -> None:
        key = (i.framework, i.value.lower(), where)
        if key in seen:
            return
        seen.add(key)
        stale = bool(i.review_by) and i.review_by < self.today
        conf = LOWER.get(i.confidence, "low") if stale else (i.confidence if i.confidence in WEIGHT else "low")
        shared = sorted(self.owners.get(i.value.lower(), set()) - {i.framework})
        out.append(Match(i, where, line.strip()[:240], conf, stale, shared))

    def attribute(self, matches: list[Match]) -> list[Attribution]:
        by: dict[str, list[Match]] = {}
        for m in matches:
            by.setdefault(m.indicator.framework, []).append(m)
        out = []
        for fw, ms in by.items():
            distinct: dict[str, Match] = {}
            for m in ms:  # one indicator counts once, however many records it is in
                v = m.indicator.value.lower()
                if v not in distinct or WEIGHT[m.confidence] > WEIGHT[distinct[v].confidence]:
                    distinct[v] = m
            score = sum(WEIGHT[m.confidence] / (1 + len(m.shared_with)) for m in distinct.values())
            strong = [m for m in distinct.values() if m.confidence == "high" and m.indicator.type not in ADDRESS_TYPES
                      and not m.shared_with]
            own = [m for m in distinct.values() if not m.shared_with]  # shared ones are not independent evidence
            level = "likely" if len(own) >= 2 and strong else "possible"
            note = ""
            if all(m.indicator.type in ADDRESS_TYPES for m in distinct.values()):
                note = "address matches only: infrastructure overlap, not a tool fingerprint"
            out.append(Attribution(fw, self.name(fw), level, round(score, 2), ms, note))
        out.sort(key=lambda a: (-(a.level == "likely"), -a.score, a.framework))
        if len(out) > 1 and out[0].level == "likely" and out[1].score >= out[0].score - 1:
            for a in out[:2]:
                a.level = "possible"
                a.note = (a.note + "; " if a.note else "") + "close to another framework's score: not separable"
        return out


def _pattern(value: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(value) + r"(?![A-Za-z0-9_])", re.I)


def import_checkout(checkout: Path, operator: Path) -> str:
    """Copy indicators.csv and LICENSE from a local checkout the operator has reviewed, and pin its commit."""
    import json
    import shutil
    import subprocess
    checkout = Path(checkout)
    csv_path = checkout / "iocs" / "indicators.csv"
    if not csv_path.is_file():
        raise ValueError(f"{checkout} has no iocs/indicators.csv: is it an agentic-attack-detections checkout?")
    with open(csv_path, encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    need = {"type", "value", "confidence", "framework", "source_url"}
    if not need <= set(header):
        raise ValueError(f"indicators.csv lacks columns {sorted(need - set(header))}")
    try:
        commit = subprocess.run(["git", "-C", str(checkout), "rev-parse", "HEAD"], capture_output=True, text=True,
                                timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        commit = ""
    dest = Path(operator) / DIR
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(csv_path, dest / "indicators.csv")
    if (checkout / "LICENSE").is_file():
        shutil.copyfile(checkout / "LICENSE", dest / "LICENSE")
    names = {}
    for d in sorted((checkout / "frameworks").iterdir()) if (checkout / "frameworks").is_dir() else []:
        readme = d / "README.md"
        if readme.is_file():
            first = readme.read_text(encoding="utf-8", errors="replace").splitlines()[:1]
            title = re.sub(r"\s*(Detection Rules and IOCs|Detections.*)$", "", first[0].lstrip("# ").strip(),
                           flags=re.I) if first else d.name
            names[d.name] = title or d.name
    lines = ["# Pinned copy of ThreatDefence/agentic-attack-detections (MIT; see LICENSE). Fletch never fetches it "
             "at run time.", "# Refresh from a local checkout you have reviewed: fletch intel import PATH",
             'repository = "https://github.com/ThreatDefence/agentic-attack-detections"',
             f"commit = {json.dumps(commit or 'unknown')}", f'imported = "{datetime.date.today().isoformat()}"',
             'files = ["indicators.csv"]', "", "[frameworks]"]
    lines += [f"{json.dumps(k)} = {json.dumps(v)}" for k, v in names.items()]
    (dest / "SOURCE.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    n = sum(1 for _ in open(dest / "indicators.csv", encoding="utf-8")) - 1
    return f"imported {n} indicators at commit {commit[:12] or 'unknown'} into {dest}"
