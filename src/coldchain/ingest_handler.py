"""Lambda: SQS -> validate -> store -> evaluate rules -> alert.

Uses SQS partial batch responses (ReportBatchItemFailures): only the messages
that actually failed are retried, and after maxReceiveCount they land in the
dead-letter queue for inspection instead of blocking the whole batch.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from typing import Any

from .log import log
from .models import Reading, ValidationError, parse_reading
from .notifier import Notifier
from .rules import RuleConfig, evaluate
from .storage import ConflictError, Repository

MAX_STATE_RETRIES = 3


def _parse_body(body: str) -> list[Reading]:
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as err:
        raise ValidationError(f"body is not valid JSON: {err.msg}") from err
    items = payload if isinstance(payload, list) else [payload]
    if not items:
        raise ValidationError("empty reading list")
    return [parse_reading(item) for item in items]


def _apply_trailer(
    trailer_id: str, readings: list[Reading], repo: Repository, cfg: RuleConfig
) -> list:
    """Run readings through the rules and save state with optimistic locking.

    If a concurrent invocation saved the same trailer first, reload and retry.
    """
    readings = sorted(readings, key=lambda r: r.ts)
    for attempt in range(1, MAX_STATE_RETRIES + 1):
        state = repo.get_state(trailer_id)
        expected_version = state.version if state else 0
        alerts = []
        stale = 0
        for reading in readings:
            result = evaluate(state, reading, cfg)
            state = result.state
            alerts.extend(result.alerts)
            stale += int(result.stale)
        try:
            repo.save_state(state, expected_version)
            if stale:
                log("info", "stale_readings_ignored", trailer_id=trailer_id, count=stale)
            return alerts
        except ConflictError:
            log("warning", "state_conflict_retry", trailer_id=trailer_id, attempt=attempt)
    raise ConflictError(trailer_id)


def process_records(
    records: list[dict[str, Any]],
    repo: Repository,
    notifier: Notifier,
    cfg: RuleConfig,
) -> list[str]:
    """Process SQS records. Returns the messageIds that should be retried."""
    failed: set[str] = set()
    by_trailer: dict[str, list[Reading]] = defaultdict(list)
    msg_ids_by_trailer: dict[str, set[str]] = defaultdict(set)

    for record in records:
        msg_id = record["messageId"]
        try:
            for reading in _parse_body(record["body"]):
                by_trailer[reading.trailer_id].append(reading)
                msg_ids_by_trailer[reading.trailer_id].add(msg_id)
        except ValidationError as err:
            # Retrying will not fix bad data; failing it routes it to the DLQ
            # after maxReceiveCount so nothing is silently dropped.
            log("error", "invalid_reading", message_id=msg_id, error=str(err))
            failed.add(msg_id)

    all_readings = [r for rs in by_trailer.values() for r in rs]
    repo.save_readings(all_readings)  # idempotent: keyed on (trailer_id, ts)

    for trailer_id, readings in by_trailer.items():
        try:
            alerts = _apply_trailer(trailer_id, readings, repo, cfg)
        except ConflictError:
            log("error", "state_conflict_exhausted", trailer_id=trailer_id)
            failed.update(msg_ids_by_trailer[trailer_id])
            continue

        for alert in alerts:
            try:
                notifier.publish(alert)
                log("info", "alert_published", **alert.to_dict())
            except Exception as err:  # noqa: BLE001 - must never lose the batch
                # A CloudWatch metric filter on this event raises an alarm.
                log("error", "ALERT_PUBLISH_FAILED", error=str(err), **alert.to_dict())

    log(
        "info",
        "batch_processed",
        records=len(records),
        readings=len(all_readings),
        trailers=len(by_trailer),
        failed=len(failed),
    )
    return sorted(failed)


# Created lazily so importing this module in tests never touches AWS.
_repo: Repository | None = None
_notifier: Notifier | None = None


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    global _repo, _notifier
    if _repo is None:
        from .notifier import SnsNotifier
        from .storage import DynamoRepository

        _repo, _notifier = DynamoRepository(), SnsNotifier()

    started = time.perf_counter()
    failed = process_records(event.get("Records", []), _repo, _notifier, RuleConfig.from_env())
    log("info", "invocation_complete", duration_ms=round((time.perf_counter() - started) * 1000, 1))
    return {"batchItemFailures": [{"itemIdentifier": mid} for mid in failed]}
