"""Command line entry point: ab-verify <bundle> [--trusted-key HEX] [--json]."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ab_verifier.verify import BundleFormatError, verify_bundle


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ab-verify", description="Verify an evidence bundle offline")
    ap.add_argument("bundle", type=Path, help="bundle .zip or directory")
    ap.add_argument("--trusted-key", help="hex Ed25519 public key obtained out of band")
    ap.add_argument("--json", action="store_true", help="machine-readable report")
    args = ap.parse_args(argv)
    try:
        rep = verify_bundle(args.bundle, args.trusted_key)
    except BundleFormatError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(rep.as_dict(), indent=2, sort_keys=True))
    else:
        status = "VERIFIED" if rep.ok else "FAILED"
        print(f"{status}: {rep.events} events, {rep.checkpoints} checkpoints, "
              f"{rep.chained_unsigned} chained-unsigned")
        if rep.first_failure:
            print(f"first failure: seq={rep.first_failure.seq} reason={rep.first_failure.reason}")
        for w in rep.warnings:
            print(f"warning: {w}")
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())
