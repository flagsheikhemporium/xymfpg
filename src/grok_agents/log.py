# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Structured logging: one JSON line per message, keyed by lead_id.

Nothing that looks like a secret is ever written here. Payload keys matching
_REDACT are replaced before serialisation, so a careless caller cannot leak an
API key into a log file.
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from .models import Message

_REDACT = ("key", "token", "secret", "password", "authorization", "cookie")


def _scrub(payload: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in payload.items():
        if any(marker in key.lower() for marker in _REDACT):
            clean[key] = "[redacted]"
        elif isinstance(value, dict):
            clean[key] = _scrub(value)
        else:
            clean[key] = value
    return clean


def log_message(message: Message, stream: TextIO | None = None) -> str:
    """Emit one JSON line for a ledger message and return it."""
    line = json.dumps(
        {
            "lead_id": message.lead_id,
            "stage": message.stage.value,
            "role": message.role,
            "address": message.address,
            "ts": round(message.ts, 3),
            "payload": _scrub(message.payload),
        },
        sort_keys=True,
        default=str,
    )
    print(line, file=stream if stream is not None else sys.stderr)
    return line


def log_event(event: str, **fields: Any) -> str:
    """Emit one JSON line for a non-ledger event (cli, source, cache)."""
    line = json.dumps({"event": event, **_scrub(fields)}, sort_keys=True, default=str)
    print(line, file=sys.stderr)
    return line
