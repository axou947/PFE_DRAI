"""What happened in the published record, day by day: the journal shown at the top of the app's Track record tab.

Everything is read from the published entries (publish/record.py read_live): nothing is recomputed, so the journal
says what readers were told each evening, including when the model was wrong.
"""

from __future__ import annotations

from .record import LiveRecord

# Event kinds, in the order they are listed when several happen on the same day.
FIRST, VERSION, ALARM_ON, ALARM_OFF, REGIME = "first", "version", "alarm_on", "alarm_off", "regime"
_ORDER = {FIRST: 0, VERSION: 1, ALARM_ON: 2, ALARM_OFF: 3, REGIME: 4}


def events(live: LiveRecord) -> list[dict]:
    """Every change between two published evenings, oldest first.

    Each event: date, kind (first, version, alarm_on, alarm_off, regime), before and after (regime names, model
    versions or None), and p_stress of that evening. A day whose file is missing (alarm_on None) changes nothing.
    """
    out: list[dict] = []
    prev: dict | None = None
    for e in live.entries:
        if e.get("alarm_on") is None:
            continue
        day, p = e["date"], e.get("p_stress")

        def add(kind: str, before=None, after=None, day=day, p=p) -> None:
            out.append({"date": day, "kind": kind, "before": before, "after": after, "p_stress": p})

        if prev is None:
            add(FIRST, after=e.get("regime"))
            if e["alarm_on"]:
                add(ALARM_ON)
        else:
            if e.get("model_version") != prev.get("model_version"):
                add(VERSION, prev.get("model_version"), e.get("model_version"))
            if e["alarm_on"] and not prev["alarm_on"]:
                add(ALARM_ON)
            elif prev["alarm_on"] and not e["alarm_on"]:
                add(ALARM_OFF)
            if e.get("regime") != prev.get("regime"):
                add(REGIME, prev.get("regime"), e.get("regime"))
        prev = e
    return sorted(out, key=lambda ev: (ev["date"], _ORDER[ev["kind"]]))


def spells(live: LiveRecord) -> list[dict]:
    """Runs of consecutive published evenings with the same regime: start, end (last day published), regime, days."""
    out: list[dict] = []
    for e in live.entries:
        if e.get("alarm_on") is None or not e.get("regime"):
            continue
        if out and out[-1]["regime"] == e["regime"]:
            out[-1]["end"] = e["date"]
            out[-1]["days"] += 1
        else:
            out.append({"regime": e["regime"], "start": e["date"], "end": e["date"], "days": 1})
    return out


def alarm_spells(live: LiveRecord) -> list[dict]:
    """Runs of consecutive published evenings with the stress alarm on: start, end, days, ongoing (still on tonight)."""
    out: list[dict] = []
    on = False
    for e in live.entries:
        if e.get("alarm_on") is None:
            continue
        if e["alarm_on"]:
            if on:
                out[-1]["end"] = e["date"]
                out[-1]["days"] += 1
            else:
                out.append({"start": e["date"], "end": e["date"], "days": 1})
        on = bool(e["alarm_on"])
    if out and on:
        out[-1]["ongoing"] = True
    for s in out:
        s.setdefault("ongoing", False)
    return out
