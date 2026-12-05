"""Reefer trailer telemetry simulator.

Generates realistic readings for a fleet of refrigerated trailers: normal
temperature drift, delivery-stop door openings, and random reefer-unit
failures where the box warms up until the unit recovers.

Examples:
  python simulator/simulate.py --trailers 20 --minutes 120 --sink stdout
  python simulator/simulate.py --trailers 20 --realtime --sink sqs --queue-url <url>
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from dataclasses import dataclass
from collections.abc import Callable, Iterator

PROFILE_BANDS = {"frozen": (-10.0, 0.0), "chilled": (33.0, 38.0), "produce": (34.0, 45.0)}
AMBIENT_F = 72.0


@dataclass
class SimTrailer:
    trailer_id: str
    profile: str
    temp_f: float
    lat: float
    lon: float
    heading: tuple[float, float]
    failing_minutes_left: int = 0
    door_minutes_left: int = 0

    @property
    def setpoint(self) -> float:
        low, high = PROFILE_BANDS[self.profile]
        return (low + high) / 2


def make_fleet(count: int, rng: random.Random) -> list[SimTrailer]:
    fleet = []
    profiles = list(PROFILE_BANDS)
    for i in range(count):
        profile = profiles[i % len(profiles)]
        low, high = PROFILE_BANDS[profile]
        fleet.append(
            SimTrailer(
                trailer_id=f"TRL-{1001 + i}",
                profile=profile,
                temp_f=rng.uniform(low + 0.5, high - 0.5),
                # Start somewhere in the continental US.
                lat=rng.uniform(33.0, 45.0),
                lon=rng.uniform(-110.0, -85.0),
                heading=(rng.uniform(-0.01, 0.01), rng.uniform(-0.01, 0.01)),
            )
        )
    return fleet


def step(trailer: SimTrailer, rng: random.Random, failure_rate: float, door_rate: float) -> None:
    """Advance one trailer by one simulated minute."""
    if trailer.failing_minutes_left == 0 and rng.random() < failure_rate:
        trailer.failing_minutes_left = rng.randint(20, 90)
    if trailer.door_minutes_left == 0 and rng.random() < door_rate:
        trailer.door_minutes_left = rng.randint(3, 25)

    if trailer.failing_minutes_left > 0:
        # Reefer unit down: box warms toward ambient.
        trailer.temp_f += (AMBIENT_F - trailer.temp_f) * 0.02 + rng.uniform(0.0, 0.2)
        trailer.failing_minutes_left -= 1
    else:
        # Unit running: pull back toward setpoint, with sensor noise.
        trailer.temp_f += (trailer.setpoint - trailer.temp_f) * 0.15 + rng.gauss(0, 0.15)

    if trailer.door_minutes_left > 0:
        trailer.temp_f += 0.25  # warm air rushing in
        trailer.door_minutes_left -= 1
    else:
        trailer.lat += trailer.heading[0]
        trailer.lon += trailer.heading[1]


def generate(
    trailers: int,
    minutes: int,
    seed: int | None = None,
    start_ts: int | None = None,
    failure_rate: float = 0.0008,
    door_rate: float = 0.004,
    force_failure: str | None = None,
) -> Iterator[list[dict]]:
    """Yield one batch of readings (one per trailer) per simulated minute."""
    rng = random.Random(seed)
    fleet = make_fleet(trailers, rng)
    ts = start_ts if start_ts is not None else int(time.time())
    for minute in range(minutes):
        batch = []
        for t in fleet:
            if force_failure == t.trailer_id and minute == 10:
                t.failing_minutes_left = 60
            step(t, rng, failure_rate, door_rate)
            batch.append(
                {
                    "trailer_id": t.trailer_id,
                    "ts": ts,
                    "temp_f": round(t.temp_f, 2),
                    "profile": t.profile,
                    "door_open": t.door_minutes_left > 0,
                    "lat": round(t.lat, 5),
                    "lon": round(t.lon, 5),
                }
            )
        yield batch
        ts += 60


def sqs_sink(queue_url: str) -> Callable[[list[dict]], None]:
    import boto3

    client = boto3.client("sqs")

    def send(batch: list[dict]) -> None:
        # SQS SendMessageBatch accepts up to 10 entries.
        for i in range(0, len(batch), 10):
            chunk = batch[i : i + 10]
            resp = client.send_message_batch(
                QueueUrl=queue_url,
                Entries=[
                    {"Id": str(n), "MessageBody": json.dumps(r)} for n, r in enumerate(chunk)
                ],
            )
            if resp.get("Failed"):
                print(f"SQS rejected {len(resp['Failed'])} messages", file=sys.stderr)

    return send


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--trailers", type=int, default=20)
    p.add_argument("--minutes", type=int, default=60, help="simulated minutes to generate")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--sink", choices=["stdout", "sqs"], default="stdout")
    p.add_argument("--queue-url", help="required for --sink sqs")
    p.add_argument(
        "--realtime", action="store_true", help="wait between batches (--interval seconds)"
    )
    p.add_argument("--interval", type=float, default=5.0)
    p.add_argument("--force-failure", help="trailer id whose reefer fails at minute 10")
    args = p.parse_args(argv)

    if args.sink == "sqs" and not args.queue_url:
        p.error("--queue-url is required with --sink sqs")

    send = (
        sqs_sink(args.queue_url)
        if args.sink == "sqs"
        else lambda batch: [print(json.dumps(r)) for r in batch]
    )
    sent = 0
    for batch in generate(
        args.trailers, args.minutes, seed=args.seed, force_failure=args.force_failure
    ):
        send(batch)
        sent += len(batch)
        if args.realtime:
            time.sleep(args.interval)
    print(f"sent {sent} readings", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
