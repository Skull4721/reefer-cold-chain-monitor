"""Structured JSON logging so CloudWatch Logs Insights can query fields."""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

_logger = logging.getLogger("coldchain")
if not _logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(handler)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False


def log(level: str, event: str, **fields: Any) -> None:
    _logger.log(
        getattr(logging, level.upper()),
        json.dumps({"level": level.upper(), "event": event, **fields}, default=str),
    )
