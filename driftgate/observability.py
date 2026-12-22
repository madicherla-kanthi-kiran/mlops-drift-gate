"""Opt-in structured event reporting for drift-gate runs.

Free-tier friendly by design (see docs/FREE_TIER.md):

* Default is fully offline: events go to a small in-memory ring buffer and
  nothing leaves the machine. No account, key or network is required.
* Set ``DRIFTGATE_EVENT_LOG=/path/events.jsonl`` to also append events to a
  local JSONL file, which any free log/error tier (or a plain ``tail``) can
  ingest later.
* A ``transport`` callable can be injected to forward events to a hosted
  service the operator has chosen and configured themselves. This module
  never reads hosted-service credentials and never sends on its own.

Secret-looking fields are redacted before an event is stored or forwarded,
so a stray token in a metric dict cannot leak into a log file.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Optional

_SECRET_KEY = re.compile(
    r"(key|token|secret|password|passwd|credential|auth|dsn|cookie|session)",
    re.IGNORECASE,
)
_MAX_BUFFER = 200


def redact(fields: dict[str, Any]) -> dict[str, Any]:
    """Return a copy with secret-looking values replaced by ``[redacted]``."""
    out: dict[str, Any] = {}
    for name, value in fields.items():
        if _SECRET_KEY.search(str(name)):
            out[name] = "[redacted]"
        elif isinstance(value, dict):
            out[name] = redact(value)
        else:
            out[name] = value
    return out


class EventReporter:
    """Collect structured events; optionally persist and/or forward them.

    Parameters
    ----------
    log_path:
        JSONL file to append to. ``None`` (default) keeps events in memory
        only. When omitted entirely, ``DRIFTGATE_EVENT_LOG`` is consulted.
    transport:
        Optional callable receiving each redacted event dict. Exceptions in
        the transport are counted, never raised into the caller's run: a
        reporting outage must not fail a drift check.
    """

    def __init__(
        self,
        log_path: Optional[str | Path] = None,
        transport: Optional[Callable[[dict[str, Any]], None]] = None,
        *,
        _from_env: bool = True,
    ) -> None:
        if log_path is None and _from_env:
            env_path = os.environ.get("DRIFTGATE_EVENT_LOG", "").strip()
            log_path = env_path or None
        self.log_path = Path(log_path) if log_path else None
        self.transport = transport
        self.events: deque[dict[str, Any]] = deque(maxlen=_MAX_BUFFER)
        self.forwarded = 0
        self.forward_failures = 0

    @property
    def offline(self) -> bool:
        """True when nothing can leave this machine (the default)."""
        return self.transport is None

    def emit(self, event_type: str, **fields: Any) -> dict[str, Any]:
        event = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "type": event_type,
            **redact(fields),
        }
        self.events.append(event)
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, default=str) + "\n")
        if self.transport is not None:
            try:
                self.transport(event)
                self.forwarded += 1
            except Exception:
                self.forward_failures += 1
        return event

    def summary(self) -> dict[str, Any]:
        return {
            "buffered": len(self.events),
            "forwarded": self.forwarded,
            "forward_failures": self.forward_failures,
            "offline": self.offline,
            "log_path": str(self.log_path) if self.log_path else None,
        }
