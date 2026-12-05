"""DynamoRepository and SnsNotifier against small in-memory fakes of the boto3
Table / SNS client interfaces (no AWS account, no moto needed)."""

from decimal import Decimal

import pytest

from coldchain.models import Alert, Reading
from coldchain.notifier import SnsNotifier
from coldchain.rules import RuleConfig, evaluate
from coldchain.storage import ConflictError, DynamoRepository


class FakeClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeTable:
    def __init__(self, keys, page_size=2):
        self.keys, self.items, self.page_size = keys, {}, page_size

    def _key(self, item):
        return tuple(item[k] for k in self.keys)

    def put_item(self, Item, ConditionExpression=None, ExpressionAttributeValues=None):
        for v in Item.values():
            assert not isinstance(v, float), "DynamoDB rejects floats; use Decimal"
        if ConditionExpression:
            current = self.items.get(self._key(Item))
            if current is not None and current.get("version") != ExpressionAttributeValues[":v"]:
                raise FakeClientError("ConditionalCheckFailedException")
        self.items[self._key(Item)] = dict(Item)

    def get_item(self, Key, ConsistentRead=False):
        item = self.items.get(self._key(Key))
        return {"Item": dict(item)} if item else {}

    def _page(self, rows, kwargs):
        start = kwargs.get("ExclusiveStartKey", 0)
        page = {"Items": rows[start:start + self.page_size]}
        if start + self.page_size < len(rows):
            page["LastEvaluatedKey"] = start + self.page_size
        return page

    def scan(self, **kwargs):
        return self._page(list(self.items.values()), kwargs)

    def query(self, KeyConditionExpression, ExpressionAttributeValues, **kwargs):
        assert KeyConditionExpression == "trailer_id = :t AND ts >= :since"
        t, since = ExpressionAttributeValues[":t"], ExpressionAttributeValues[":since"]
        rows = sorted((i for i in self.items.values() if i["trailer_id"] == t and i["ts"] >= since),
                      key=lambda i: i["ts"])
        return self._page(rows, kwargs)

    def batch_writer(self, overwrite_by_pkeys):
        table = self

        class Writer:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def put_item(self, Item):
                table.put_item(Item=Item)

        return Writer()


class FakeResource:
    def __init__(self):
        self.tables = {
            "readings": FakeTable(["trailer_id", "ts"]),
            "state": FakeTable(["trailer_id"]),
        }

    def Table(self, name):
        return self.tables[name]


@pytest.fixture
def repo():
    return DynamoRepository("readings", "state", ttl_days=30, resource=FakeResource())


T0 = 1_700_000_000


def test_readings_round_trip_with_ttl_and_pagination(repo):
    readings = [Reading("TRL-1", T0 + m * 60, 35.25, "chilled", lat=44.1) for m in range(5)]
    repo.save_readings(readings + [Reading("TRL-2", T0, 1.0, "frozen")])
    stored = repo._readings.items[("TRL-1", T0)]
    assert stored["temp_f"] == Decimal("35.25")
    assert stored["expires_at"] == T0 + 30 * 86400
    assert "lon" not in stored  # None values are not written
    back = repo.get_readings("TRL-1", T0 + 60)
    assert [r.ts for r in back] == [T0 + m * 60 for m in range(1, 5)]
    assert back[0].temp_f == 35.25 and back[0].lon is None


def test_state_optimistic_locking(repo):
    state = evaluate(None, Reading("TRL-1", T0, 50.0, "chilled"), RuleConfig()).state
    saved = repo.save_state(state, expected_version=0)
    assert saved.version == 1
    loaded = repo.get_state("TRL-1")
    assert loaded.version == 1 and loaded.out_of_range_since == T0 and loaded.last_temp_f == 50.0
    with pytest.raises(ConflictError):
        repo.save_state(loaded, expected_version=0)  # stale writer loses
    repo.save_state(loaded, expected_version=1)
    assert repo.get_state("TRL-1").version == 2


def test_other_dynamo_errors_propagate(repo, monkeypatch):
    def boom(**kwargs):
        raise FakeClientError("ProvisionedThroughputExceededException")

    monkeypatch.setattr(repo._state, "put_item", boom)
    state = evaluate(None, Reading("TRL-1", T0, 35.0, "chilled"), RuleConfig()).state
    with pytest.raises(FakeClientError):
        repo.save_state(state, 0)


def test_list_states_paginates_and_sorts(repo):
    for tid in ("TRL-3", "TRL-1", "TRL-2"):
        repo.save_state(evaluate(None, Reading(tid, T0, 35.0, "chilled"), RuleConfig()).state, 0)
    assert [s.trailer_id for s in repo.list_states()] == ["TRL-1", "TRL-2", "TRL-3"]
    assert repo.get_state("NOPE") is None


def test_sns_notifier_publishes_with_attributes():
    calls = []

    class FakeSns:
        def publish(self, **kwargs):
            calls.append(kwargs)

    alert = Alert("TRL-1", "TEMP_BREACH", T0, "Trailer TRL-1 is warm", details={"temp_f": 45.0})
    SnsNotifier("arn:aws:sns:us-east-1:123:alerts", client=FakeSns()).publish(alert)
    (call,) = calls
    assert call["TopicArn"].endswith(":alerts")
    assert call["Subject"].startswith("[CRITICAL] TEMP_BREACH")
    assert len(call["Subject"]) <= 100
    assert call["MessageAttributes"]["severity"]["StringValue"] == "CRITICAL"
    assert "Trailer TRL-1 is warm" in call["Message"]
