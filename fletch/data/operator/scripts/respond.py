"""Stand-in response tool: prints what it would do and changes nothing. Replace with calls to your firewall and EDR."""

import sys

if __name__ == "__main__":
    action, *target = sys.argv[1:]
    print(f"[example tool] would {action} {' '.join(target)}; no change made. Wire this to your own tooling.")
