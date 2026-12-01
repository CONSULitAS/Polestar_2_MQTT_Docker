"""Container healthcheck: the polling loop must have refreshed its heartbeat recently."""

from __future__ import annotations

import os
import time
from pathlib import Path

from polestar_mqtt.config import DEFAULT_HEALTH_FILE


# Generous bound: one slow cycle (timeouts and retries) may block the heartbeat.
DEFAULT_MAX_AGE_SECONDS = 900


def check(path: Path, max_age: float, now: float | None = None) -> bool:
    try:
        heartbeat = float(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    current = time.time() if now is None else now
    return 0 <= current - heartbeat <= max_age


def main() -> int:
    path = Path(os.environ.get("POLESTAR_HEALTH_FILE", "").strip() or DEFAULT_HEALTH_FILE)
    try:
        max_age = float(os.environ.get("POLESTAR_HEALTH_MAX_AGE", DEFAULT_MAX_AGE_SECONDS))
    except ValueError:
        max_age = DEFAULT_MAX_AGE_SECONDS
    return 0 if check(path, max_age) else 1


if __name__ == "__main__":
    raise SystemExit(main())
