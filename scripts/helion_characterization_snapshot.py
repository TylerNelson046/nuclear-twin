#!/usr/bin/env python3
"""Generate or print the Helion Mode A §2c KPI characterization baseline.

Usage:
  python scripts/helion_characterization_snapshot.py
  python scripts/helion_characterization_snapshot.py --write
  python scripts/helion_characterization_snapshot.py --write --output path/to/file.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from helion_characterization import (  # noqa: E402
    DEFAULT_BASELINE_PATH,
    build_characterization_snapshot,
    write_characterization_snapshot,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Helion single-pulse §2c KPI characterization snapshot",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help=f"Write baseline JSON (default: {DEFAULT_BASELINE_PATH})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_BASELINE_PATH,
        help="Output path when using --write",
    )
    args = parser.parse_args()

    if args.write:
        out = write_characterization_snapshot(args.output)
        print(f"Wrote characterization snapshot → {out}")
        return 0

    print(json.dumps(build_characterization_snapshot(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
