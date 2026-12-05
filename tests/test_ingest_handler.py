import json

import pytest

from coldchain import ingest_handler
from coldchain.ingest_handler import process_records
from coldchain.notifier import RecordingNotifier
from coldchain.rules import RuleConfig
from coldchain.storage import ConflictError, InMemoryRepository

CFG = RuleConfig(temp_grace_seconds=600, door_grace_seconds=900)
T0 = 1_700_000_000


def msg(mid, **fields):
    body = {"trailer_id": "TRL-1", "ts": T0, "temp_f": 35.0, "profile": "chilled", **fields}
    return {"messageId": mid, "body": json.dumps(body)}


def test_valid_batch_is_stored_and_state_updated():
    repo, notifier = InMemoryRepository(), RecordingNotifier()
    failed = process_records(
        [msg("a"), msg("b", ts=T0 + 60), msg("c", trailer_id="TRL-2")], repo, notifier, CFG
    )
    assert failed == []
    assert len(repo.readings) == 3
    assert repo.get_state("TRL-1").last_ts == T0 + 60
    assert repo.get_state("TRL-2") is not None


def test_bad_messages_are_reported_individually():
    repo, notifier = InMemoryRepository(), RecordingNotifier()
    records = [msg("good"), {"messageId": "bad-json", "body": "{nope"}, msg("bad-temp", temp_f="x")]
    failed = process_records(records, repo, notifier, CFG)
    assert failed == ["bad-json", "bad-temp"]
    assert len(repo.readings) == 1


def test_list_body_and_out_of_order_batch():
    repo, notifier = InMemoryRepository(), RecordingNotifier()
    readings = [
        {"trailer_id": "TRL-1", "ts": T0 + m * 60, "temp_f": 45.0, "profile": "chilled"}
        for m in range(15)
    ]
    readings.reverse()  # arrives backwards; handler must sort before evaluating
    failed = process_records(
        [{"messageId": "x", "body": json.dumps(readings)}], repo, notifier, CFG
    )
    assert failed == []
    assert [a.kind for a in notifier.alerts] == ["TEMP_BREACH"]


def test_alert_sent_once_across_many_batches():
    repo, notifier = InMemoryRepository(), RecordingNotifier()
    for m in range(30):
        process_records([msg(f"m{m}", ts=T0 + m * 60, temp_f=50.0)], repo, notifier, CFG)
    assert [a.kind for a in notifier.alerts] == ["TEMP_BREACH"]


def test_redelivered_batch_does_not_duplicate_alert():
    repo, notifier = InMemoryRepository(), RecordingNotifier()
    batch = [msg(f"m{m}", ts=T0 + m * 60, temp_f=50.0) for m in range(12)]
    process_records(batch, repo, notifier, CFG)
    process_records(batch, repo, notifier, CFG)  # SQS at-least-once redelivery
    assert len(notifier.alerts) == 1
    assert len(repo.readings) == 12


def test_sns_failure_does_not_fail_batch(caplog):
    repo, notifier = InMemoryRepository(), RecordingNotifier(fail=True)
    batch = [msg(f"m{m}", ts=T0 + m * 60, temp_f=50.0) for m in range(12)]
    assert process_records(batch, repo, notifier, CFG) == []
    assert repo.get_state("TRL-1").temp_alert_active


class FlakyRepo(InMemoryRepository):
    """Simulates another Lambda invocation winning the race N times."""

    def __init__(self, conflicts):
        super().__init__()
        self.conflicts = conflicts

    def save_state(self, state, expected_version):
        if self.conflicts > 0:
            self.conflicts -= 1
            raise ConflictError(state.trailer_id)
        return super().save_state(state, expected_version)


def test_optimistic_lock_conflict_is_retried():
    repo = FlakyRepo(conflicts=2)
    assert process_records([msg("a")], repo, RecordingNotifier(), CFG) == []
    assert repo.get_state("TRL-1").version == 1


def test_exhausted_retries_fail_only_that_trailers_messages():
    repo = FlakyRepo(conflicts=99)
    failed = process_records([msg("a"), msg("b", ts=T0 + 60)], repo, RecordingNotifier(), CFG)
    assert failed == ["a", "b"]


def test_lambda_handler_returns_partial_batch_response(monkeypatch):
    repo, notifier = InMemoryRepository(), RecordingNotifier()
    monkeypatch.setattr(ingest_handler, "_repo", repo)
    monkeypatch.setattr(ingest_handler, "_notifier", notifier)
    out = ingest_handler.lambda_handler(
        {"Records": [msg("ok"), {"messageId": "bad", "body": "[]"}]}, None
    )
    assert out == {"batchItemFailures": [{"itemIdentifier": "bad"}]}


@pytest.mark.parametrize("trailers", [1, 20])
def test_simulated_fleet_end_to_end(trailers):
    from simulate import generate

    repo, notifier = InMemoryRepository(), RecordingNotifier()
    n = 0
    for batch in generate(trailers, 120, seed=1, start_ts=T0, failure_rate=0, door_rate=0,
                          force_failure="TRL-1001"):
        records = [{"messageId": str(n + i), "body": json.dumps(r)} for i, r in enumerate(batch)]
        n += len(records)
        assert process_records(records, repo, notifier, CFG) == []
    kinds = [a.kind for a in notifier.alerts if a.trailer_id == "TRL-1001"]
    assert kinds == ["TEMP_BREACH", "TEMP_RECOVERED"]
    assert all(a.trailer_id == "TRL-1001" for a in notifier.alerts)
