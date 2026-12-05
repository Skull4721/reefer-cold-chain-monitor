"""Lambda behind API Gateway (HTTP API, payload v2) that serves the dashboard.

Routes:
  GET /trailers                              -> latest status of every trailer
  GET /trailers/{trailer_id}/readings?minutes=60 -> temperature history
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from typing import Any

from .models import PROFILES, TrailerState
from .storage import Repository

STALE_AFTER_SECONDS = int(os.environ.get("STALE_AFTER_SECONDS", "300"))
MAX_MINUTES = 24 * 60


def _response(status: int, body: Any) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store",
        },
        "body": json.dumps(body, default=str),
    }


def trailer_status(state: TrailerState, now: int) -> str:
    if state.temp_alert_active:
        return "ALERT"
    if now - state.last_ts > STALE_AFTER_SECONDS:
        return "OFFLINE"
    if state.door_alert_active or state.out_of_range_since is not None:
        return "WARNING"
    return "OK"


def _summary(state: TrailerState, now: int) -> dict[str, Any]:
    low, high = PROFILES[state.profile]
    return {
        "trailer_id": state.trailer_id,
        "profile": state.profile,
        "allowed_min_f": low,
        "allowed_max_f": high,
        "temp_f": state.last_temp_f,
        "door_open": state.door_open,
        "lat": state.lat,
        "lon": state.lon,
        "last_seen": state.last_ts,
        "status": trailer_status(state, now),
        "out_of_range_since": state.out_of_range_since,
    }


def route(
    event: dict[str, Any], repo: Repository, now_fn: Callable[[], float] = time.time
) -> dict[str, Any]:
    now = int(now_fn())
    route_key = event.get("routeKey", "")

    if route_key == "GET /trailers":
        trailers = [_summary(s, now) for s in repo.list_states()]
        counts: dict[str, int] = {}
        for t in trailers:
            counts[t["status"]] = counts.get(t["status"], 0) + 1
        return _response(200, {"generated_at": now, "counts": counts, "trailers": trailers})

    if route_key == "GET /trailers/{trailer_id}/readings":
        trailer_id = (event.get("pathParameters") or {}).get("trailer_id", "")
        raw = (event.get("queryStringParameters") or {}).get("minutes", "60")
        try:
            minutes = int(raw)
        except ValueError:
            return _response(400, {"error": "minutes must be an integer"})
        if not 1 <= minutes <= MAX_MINUTES:
            return _response(400, {"error": f"minutes must be between 1 and {MAX_MINUTES}"})
        if repo.get_state(trailer_id) is None:
            return _response(404, {"error": f"trailer '{trailer_id}' not found"})
        readings = repo.get_readings(trailer_id, now - minutes * 60)
        return _response(
            200,
            {
                "trailer_id": trailer_id,
                "minutes": minutes,
                "readings": [
                    {"ts": r.ts, "temp_f": r.temp_f, "door_open": r.door_open} for r in readings
                ],
            },
        )

    return _response(404, {"error": "route not found"})


_repo: Repository | None = None


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    global _repo
    if _repo is None:
        from .storage import DynamoRepository

        _repo = DynamoRepository()
    return route(event, _repo)
