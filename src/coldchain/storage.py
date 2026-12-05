"""Persistence layer.

`DynamoRepository` is what runs in AWS. `InMemoryRepository` has the same
behaviour (including optimistic-locking conflicts) and is used by the tests
and the local demo, so the business logic is tested without mocking boto3.
"""

from __future__ import annotations

import copy
import os
from decimal import Decimal
from collections.abc import Iterable
from typing import Any, Protocol

from .models import Reading, TrailerState


class ConflictError(Exception):
    """Another invocation updated the trailer state first."""


class Repository(Protocol):
    def save_readings(self, readings: Iterable[Reading]) -> None: ...
    def get_state(self, trailer_id: str) -> TrailerState | None: ...
    def save_state(self, state: TrailerState, expected_version: int) -> TrailerState: ...
    def list_states(self) -> list[TrailerState]: ...
    def get_readings(self, trailer_id: str, since_ts: int) -> list[Reading]: ...


class InMemoryRepository:
    def __init__(self) -> None:
        self.readings: dict[tuple[str, int], Reading] = {}
        self.states: dict[str, TrailerState] = {}

    def save_readings(self, readings: Iterable[Reading]) -> None:
        for r in readings:
            self.readings[(r.trailer_id, r.ts)] = r  # same key overwrites, like DynamoDB

    def get_state(self, trailer_id: str) -> TrailerState | None:
        state = self.states.get(trailer_id)
        return copy.deepcopy(state) if state else None

    def save_state(self, state: TrailerState, expected_version: int) -> TrailerState:
        current = self.states.get(state.trailer_id)
        current_version = current.version if current else 0
        if current_version != expected_version:
            raise ConflictError(state.trailer_id)
        saved = copy.deepcopy(state)
        saved.version = expected_version + 1
        self.states[state.trailer_id] = saved
        return copy.deepcopy(saved)

    def list_states(self) -> list[TrailerState]:
        return [copy.deepcopy(s) for s in sorted(self.states.values(), key=lambda s: s.trailer_id)]

    def get_readings(self, trailer_id: str, since_ts: int) -> list[Reading]:
        return sorted(
            (r for (tid, ts), r in self.readings.items() if tid == trailer_id and ts >= since_ts),
            key=lambda r: r.ts,
        )


def _to_dynamo(value: Any) -> Any:
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_dynamo(v) for k, v in value.items() if v is not None}
    return value


def _from_dynamo(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _from_dynamo(v) for k, v in value.items()}
    return value


class DynamoRepository:
    def __init__(
        self,
        readings_table: str | None = None,
        state_table: str | None = None,
        ttl_days: int | None = None,
        resource: Any = None,
    ) -> None:
        if resource is None:
            import boto3  # provided by the Lambda runtime

            resource = boto3.resource("dynamodb")
        self._readings = resource.Table(readings_table or os.environ["READINGS_TABLE"])
        self._state = resource.Table(state_table or os.environ["STATE_TABLE"])
        self._ttl_seconds = (ttl_days or int(os.environ.get("READING_TTL_DAYS", "30"))) * 86400

    def save_readings(self, readings: Iterable[Reading]) -> None:
        with self._readings.batch_writer(overwrite_by_pkeys=["trailer_id", "ts"]) as batch:
            for r in readings:
                item = _to_dynamo(r.to_dict())
                item["expires_at"] = r.ts + self._ttl_seconds
                batch.put_item(Item=item)

    def get_state(self, trailer_id: str) -> TrailerState | None:
        item = self._state.get_item(Key={"trailer_id": trailer_id}, ConsistentRead=True).get("Item")
        return TrailerState.from_dict(_from_dynamo(item)) if item else None

    def save_state(self, state: TrailerState, expected_version: int) -> TrailerState:
        item = state.to_dict()
        item["version"] = expected_version + 1
        # _to_dynamo drops None values; an absent attribute reads back as None.
        try:
            self._state.put_item(
                Item=_to_dynamo(item),
                ConditionExpression="attribute_not_exists(trailer_id) OR version = :v",
                ExpressionAttributeValues={":v": expected_version},
            )
        except Exception as err:
            # botocore's ClientError carries the AWS error code in .response
            code = getattr(err, "response", {}).get("Error", {}).get("Code")
            if code == "ConditionalCheckFailedException":
                raise ConflictError(state.trailer_id) from err
            raise
        return TrailerState.from_dict(item)

    def list_states(self) -> list[TrailerState]:
        items: list[dict[str, Any]] = []
        kwargs: dict[str, Any] = {}
        while True:  # a fleet's state table is small; scan with pagination
            page = self._state.scan(**kwargs)
            items.extend(page.get("Items", []))
            if "LastEvaluatedKey" not in page:
                break
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        states = [TrailerState.from_dict(_from_dynamo(i)) for i in items]
        return sorted(states, key=lambda s: s.trailer_id)

    def get_readings(self, trailer_id: str, since_ts: int) -> list[Reading]:
        items: list[dict[str, Any]] = []
        kwargs: dict[str, Any] = {
            "KeyConditionExpression": "trailer_id = :t AND ts >= :since",
            "ExpressionAttributeValues": {":t": trailer_id, ":since": since_ts},
        }
        while True:
            page = self._readings.query(**kwargs)
            items.extend(page.get("Items", []))
            if "LastEvaluatedKey" not in page:
                break
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        fields = set(Reading.__dataclass_fields__)
        return [Reading(**{k: v for k, v in _from_dynamo(i).items() if k in fields}) for i in items]
