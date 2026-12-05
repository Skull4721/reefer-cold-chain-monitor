"""Data models and input validation for reefer telemetry.

The Lambda functions deliberately use only the standard library (plus boto3,
which the AWS runtime provides), so the deployment package stays tiny and has
no third-party supply-chain surface.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# Allowed temperature band (°F) for each load profile.
PROFILES: dict[str, tuple[float, float]] = {
    "frozen": (-10.0, 0.0),  # ice cream, frozen meat
    "chilled": (33.0, 38.0),  # dairy, fresh meat
    "produce": (34.0, 45.0),  # most fresh produce
}

# Readings outside this window are sensor faults, not real temperatures.
SENSOR_MIN_F = -40.0
SENSOR_MAX_F = 140.0


class ValidationError(ValueError):
    """Raised when an incoming reading is malformed."""


@dataclass(frozen=True)
class Reading:
    trailer_id: str
    ts: int  # epoch seconds, set by the device
    temp_f: float
    profile: str
    door_open: bool = False
    lat: float | None = None
    lon: float | None = None

    @property
    def band(self) -> tuple[float, float]:
        return PROFILES[self.profile]

    @property
    def in_range(self) -> bool:
        low, high = self.band
        return low <= self.temp_f <= high

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _require(payload: dict[str, Any], key: str) -> Any:
    if key not in payload or payload[key] is None:
        raise ValidationError(f"missing required field '{key}'")
    return payload[key]


def parse_reading(payload: Any) -> Reading:
    """Validate a raw JSON object and turn it into a Reading."""
    if not isinstance(payload, dict):
        raise ValidationError("reading must be a JSON object")

    trailer_id = _require(payload, "trailer_id")
    if not isinstance(trailer_id, str) or not trailer_id.strip() or len(trailer_id) > 64:
        raise ValidationError("trailer_id must be a non-empty string of at most 64 chars")

    ts = _require(payload, "ts")
    if isinstance(ts, bool) or not isinstance(ts, (int, float)) or ts <= 0:
        raise ValidationError("ts must be a positive epoch-seconds number")

    temp = _require(payload, "temp_f")
    if isinstance(temp, bool) or not isinstance(temp, (int, float)):
        raise ValidationError("temp_f must be a number")
    if not SENSOR_MIN_F <= temp <= SENSOR_MAX_F:
        raise ValidationError(f"temp_f {temp} is outside the sensor's physical range")

    profile = _require(payload, "profile")
    if profile not in PROFILES:
        raise ValidationError(f"unknown profile '{profile}'; expected one of {sorted(PROFILES)}")

    door_open = payload.get("door_open", False)
    if not isinstance(door_open, bool):
        raise ValidationError("door_open must be true or false")

    lat, lon = payload.get("lat"), payload.get("lon")
    for name, value, limit in (("lat", lat, 90), ("lon", lon, 180)):
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float)) or abs(value) > limit
        ):
            raise ValidationError(f"{name} is invalid")

    return Reading(
        trailer_id=trailer_id.strip(),
        ts=int(ts),
        temp_f=round(float(temp), 2),
        profile=profile,
        door_open=door_open,
        lat=None if lat is None else float(lat),
        lon=None if lon is None else float(lon),
    )


@dataclass
class TrailerState:
    """Latest known condition of one trailer, plus alert bookkeeping."""

    trailer_id: str
    profile: str
    last_ts: int = 0
    last_temp_f: float | None = None
    door_open: bool = False
    lat: float | None = None
    lon: float | None = None
    out_of_range_since: int | None = None
    door_open_since: int | None = None
    temp_alert_active: bool = False
    door_alert_active: bool = False
    version: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TrailerState:
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass(frozen=True)
class Alert:
    trailer_id: str
    kind: str  # TEMP_BREACH | TEMP_RECOVERED | DOOR_OPEN_TOO_LONG | DOOR_CLOSED
    ts: int
    message: str
    severity: str = "CRITICAL"
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
