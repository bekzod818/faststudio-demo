"""When the next reset runs (shared by the reset job and the landing page)."""

from __future__ import annotations

from datetime import datetime, timedelta


def next_run(now: datetime, interval_minutes: int) -> datetime:
    """The next wall-clock multiple of the interval after ``now`` (UTC)."""
    step = interval_minutes * 60
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elapsed = (now - midnight).total_seconds()
    return midnight + timedelta(seconds=(int(elapsed // step) + 1) * step)
