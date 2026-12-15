"""Replay a live stress episode from the bulletins as they were published (docs/TRACK_RECORD.md).

Nothing is recomputed: each day shows the entry written that evening (regime, calibrated P(stress), alarm),
with when it was published and its sha256, so a reader can check that the alarm came before the storm.
The episodes are those the daily job scored in the challenger scorecard (track_record/challengers/).
"""

from __future__ import annotations

import pandas as pd

from .record import LiveRecord


def live_episodes(scorecard: dict | None) -> list[dict]:
    """Live episodes of the published model, newest first: start date, status and latency (trading days)."""
    out = []
    for ep in (scorecard or {}).get("episodes", []):
        call = next((c for name, c in (ep.get("calls") or {}).items() if "published" in name), {})
        out.append({"start": ep["start"], "status": call.get("status"), "latency_days": call.get("latency_days")})
    return sorted(out, key=lambda e: e["start"], reverse=True)


def window(live: LiveRecord, start: str, before: int = 5, after: int = 10) -> list[dict]:
    """The published days around an episode start: `before` days ahead of it, `after` days from it."""
    days = [e for e in live.entries if e.get("regime")]
    first = next((i for i, e in enumerate(days) if e["date"] >= start), len(days))
    return days[max(0, first - before) : first + after]


def first_alarm(days: list[dict], start: str) -> dict | None:
    """The first day of the alarm spell that covers the episode start (the alarm the reader would have seen)."""
    spell = None
    for e in days:
        if e.get("alarm_on"):
            spell = spell or e
        else:
            spell = None
        if e["date"] >= start:
            return spell
    return spell


def published_local(entry: dict, tz: str = "Europe/Paris") -> pd.Timestamp | None:
    """When the entry was published, in the reader's time zone."""
    at = entry.get("published_at")
    return None if not at else pd.Timestamp(at).tz_convert(tz)
