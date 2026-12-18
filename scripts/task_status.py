#!/usr/bin/env python3
"""Count task completion from the spec files, so reported numbers are derived, not remembered.

Usage: python scripts/task_status.py [--open]   (--open also lists every unchecked task)
A checked task must carry CI evidence; scripts/check_spec_traceability.py enforces that.
"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LINE = re.compile(r"^- \[( |x)\] (\S+) (.*)$")


def main() -> int:
    show_open = "--open" in sys.argv
    total_done = total = 0
    print(f"{'spec':<22}{'done':>5}{'total':>7}")
    for f in sorted((ROOT / ".kiro/specs").glob("*/tasks.md")):
        done = n = 0
        opened = []
        for line in f.read_text().splitlines():
            m = LINE.match(line)
            if not m:
                continue
            n += 1
            if m.group(1) == "x":
                done += 1
            else:
                opened.append((m.group(2), m.group(3)[:110]))
        print(f"{f.parent.name:<22}{done:>5}{n:>7}")
        total_done, total = total_done + done, total + n
        if show_open:
            for tid, text in opened:
                print(f"    open {tid}: {text}")
    print(f"{'ALL':<22}{total_done:>5}{total:>7}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
