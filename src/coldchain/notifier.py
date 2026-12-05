"""Alert delivery."""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

from .models import Alert


class Notifier(Protocol):
    def publish(self, alert: Alert) -> None: ...


class SnsNotifier:
    def __init__(self, topic_arn: str | None = None, client: Any = None) -> None:
        if client is None:
            import boto3

            client = boto3.client("sns")
        self._client = client
        self._topic_arn = topic_arn or os.environ["ALERT_TOPIC_ARN"]

    def publish(self, alert: Alert) -> None:
        self._client.publish(
            TopicArn=self._topic_arn,
            Subject=f"[{alert.severity}] {alert.kind} - trailer {alert.trailer_id}"[:100],
            Message=f"{alert.message}\n\n{json.dumps(alert.to_dict(), indent=2, default=str)}",
            MessageAttributes={
                "kind": {"DataType": "String", "StringValue": alert.kind},
                "severity": {"DataType": "String", "StringValue": alert.severity},
            },
        )


class RecordingNotifier:
    """Collects alerts in memory (tests and local demo)."""

    def __init__(self, fail: bool = False) -> None:
        self.alerts: list[Alert] = []
        self.fail = fail

    def publish(self, alert: Alert) -> None:
        if self.fail:
            raise RuntimeError("simulated SNS outage")
        self.alerts.append(alert)
