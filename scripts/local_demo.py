"""Run the whole pipeline locally with no AWS account.

Simulates a fleet, pushes readings through the same `process_records` code the
Lambda uses (in-memory storage instead of DynamoDB), and prints every alert.
It also reports processing throughput.

  python scripts/local_demo.py --trailers 20 --minutes 180
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "simulator")]

from coldchain.ingest_handler import process_records  # noqa: E402
from coldchain.notifier import RecordingNotifier  # noqa: E402
from coldchain.rules import RuleConfig  # noqa: E402
from coldchain.storage import InMemoryRepository  # noqa: E402
from simulate import generate  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--trailers", type=int, default=20)
    p.add_argument("--minutes", type=int, default=180)
    p.add_argument("--seed", type=int, default=7)
    args = p.parse_args()

    logging.getLogger("coldchain").setLevel(logging.WARNING)  # keep the demo output readable
    repo, notifier, cfg = InMemoryRepository(), RecordingNotifier(), RuleConfig()
    total, n = 0, 0
    started = time.perf_counter()
    for batch in generate(
        args.trailers,
        args.minutes,
        seed=args.seed,
        start_ts=1_700_000_000,
        force_failure="TRL-1002",
    ):
        records = [{"messageId": f"m{n + i}", "body": json.dumps(r)} for i, r in enumerate(batch)]
        n += len(records)
        process_records(records, repo, notifier, cfg)
        total += len(batch)
    elapsed = time.perf_counter() - started

    print(f"\nProcessed {total:,} readings from {args.trailers} trailers in {elapsed:.2f}s "
          f"({total / elapsed:,.0f} readings/sec)\n")
    for a in notifier.alerts:
        print(f"  [{a.severity:<8}] {a.kind:<20} {a.message}")
    print(f"\n{len(notifier.alerts)} alerts total")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
