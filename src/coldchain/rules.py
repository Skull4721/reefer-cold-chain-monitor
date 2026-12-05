"""Breach-detection rules.

A single out-of-range reading is not an alert: defrost cycles and door opens
cause short spikes. An alert fires only when a trailer stays out of range for
longer than a grace period, fires once per incident, and sends a recovery
notice when the trailer comes back into range.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace

from .models import Alert, Reading, TrailerState


@dataclass(frozen=True)
class RuleConfig:
    temp_grace_seconds: int = 10 * 60
    door_grace_seconds: int = 15 * 60

    @classmethod
    def from_env(cls) -> RuleConfig:
        return cls(
            temp_grace_seconds=int(os.environ.get("TEMP_GRACE_MINUTES", "10")) * 60,
            door_grace_seconds=int(os.environ.get("DOOR_GRACE_MINUTES", "15")) * 60,
        )


@dataclass
class EvalResult:
    state: TrailerState
    alerts: list[Alert] = field(default_factory=list)
    stale: bool = False  # reading was older than the state and was ignored


def _minutes(seconds: int) -> int:
    return seconds // 60


def evaluate(state: TrailerState | None, reading: Reading, cfg: RuleConfig) -> EvalResult:
    """Apply one reading to a trailer's state and return any alerts to send."""
    if state is None:
        state = TrailerState(trailer_id=reading.trailer_id, profile=reading.profile)

    # SQS does not guarantee order. Old readings are still stored for history,
    # but they must not move the alert state machine backwards.
    if reading.ts <= state.last_ts:
        return EvalResult(state=state, stale=True)

    new = replace(
        state,
        profile=reading.profile,
        last_ts=reading.ts,
        last_temp_f=reading.temp_f,
        door_open=reading.door_open,
        lat=reading.lat if reading.lat is not None else state.lat,
        lon=reading.lon if reading.lon is not None else state.lon,
    )
    alerts: list[Alert] = []
    low, high = reading.band

    # Temperature rule
    if not reading.in_range:
        if new.out_of_range_since is None:
            new.out_of_range_since = reading.ts
        elapsed = reading.ts - new.out_of_range_since
        if elapsed >= cfg.temp_grace_seconds and not new.temp_alert_active:
            new.temp_alert_active = True
            alerts.append(
                Alert(
                    trailer_id=reading.trailer_id,
                    kind="TEMP_BREACH",
                    ts=reading.ts,
                    message=(
                        f"Trailer {reading.trailer_id} ({reading.profile}) is at "
                        f"{reading.temp_f:.1f}°F, outside {low:.0f}-{high:.0f}°F "
                        f"for {_minutes(elapsed)} min."
                    ),
                    details={
                        "temp_f": reading.temp_f,
                        "allowed_min_f": low,
                        "allowed_max_f": high,
                        "minutes_out_of_range": _minutes(elapsed),
                        "lat": new.lat,
                        "lon": new.lon,
                    },
                )
            )
    else:
        if new.temp_alert_active:
            alerts.append(
                Alert(
                    trailer_id=reading.trailer_id,
                    kind="TEMP_RECOVERED",
                    ts=reading.ts,
                    severity="INFO",
                    message=(
                        f"Trailer {reading.trailer_id} is back in range at "
                        f"{reading.temp_f:.1f}°F after "
                        f"{_minutes(reading.ts - (new.out_of_range_since or reading.ts))} min."
                    ),
                    details={"temp_f": reading.temp_f},
                )
            )
        new.out_of_range_since = None
        new.temp_alert_active = False

    # Door rule
    if reading.door_open:
        if new.door_open_since is None:
            new.door_open_since = reading.ts
        elapsed = reading.ts - new.door_open_since
        if elapsed >= cfg.door_grace_seconds and not new.door_alert_active:
            new.door_alert_active = True
            alerts.append(
                Alert(
                    trailer_id=reading.trailer_id,
                    kind="DOOR_OPEN_TOO_LONG",
                    ts=reading.ts,
                    severity="WARNING",
                    message=(
                        f"Trailer {reading.trailer_id} door has been open "
                        f"for {_minutes(elapsed)} min."
                    ),
                    details={"minutes_open": _minutes(elapsed), "temp_f": reading.temp_f},
                )
            )
    else:
        if new.door_alert_active:
            alerts.append(
                Alert(
                    trailer_id=reading.trailer_id,
                    kind="DOOR_CLOSED",
                    ts=reading.ts,
                    severity="INFO",
                    message=f"Trailer {reading.trailer_id} door is closed.",
                )
            )
        new.door_open_since = None
        new.door_alert_active = False

    return EvalResult(state=new, alerts=alerts)
