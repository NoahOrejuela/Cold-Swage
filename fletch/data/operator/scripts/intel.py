"""Look a value up in the pinned agentic-attack-framework indicator set (intel/agentic-attack-detections).

    intel.py VALUE      exact match (case-insensitive), then indicators contained in VALUE

Prints one line per hit: framework, type, confidence, the indicator, and the public source. Read-only."""

import csv
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "intel" / "agentic-attack-detections" / "indicators.csv"


def main(argv):
    if len(argv) != 1 or not argv[0].strip():
        print(__doc__, file=sys.stderr)
        return 2
    if not DATA.is_file():
        print("no indicator set installed (fletch intel import PATH)")
        return 0
    value = argv[0].strip().lower()
    exact, inside = [], []
    with open(DATA, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            v = (r.get("value") or "").strip().lower()
            if r.get("type") == "port" or len(v) < 4:
                continue
            if v == value:
                exact.append(r)
            elif len(v) >= 6 and v in value:
                inside.append(r)
    for label, rows in (("exact", exact), ("contained", inside[:20])):
        for r in rows:
            print(f"{label}: framework={r['framework']} type={r['type']} confidence={r['confidence']} "
                  f"value={r['value']!r} reported={r.get('reported', '')} source={r.get('source', '')} "
                  f"{r.get('source_url', '')}")
    if not exact and not inside:
        print("no match in the agentic attack framework indicator set")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
