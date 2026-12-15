"""Saved copy of the last download, so the app opens in seconds and still works without a network (docs/FAST_START.md).

Only the app and `prepare` use it. Publishing and every other command always download, as before: a published
bulletin is never built from a saved copy.

One file per data source and data settings (provider, start, end, point-in-time, region), overwritten at each
successful download. It keeps what the pipeline needs to read the data as if just downloaded: the series, which of
them are dated by release day (ALFRED), and whether the values are live.
"""

from __future__ import annotations

import hashlib
import json
import pickle
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from ..config import resolve

TZ = "Europe/Paris"
#: Sources read over the network: the only ones worth saving (synthetic and csv are already local).
NETWORK = ("fred", "tiingo", "yahoo", "euro", "regional")


class NoSnapshotError(RuntimeError):
    """Offline, and nothing was ever downloaded with these settings."""


@dataclass
class Snapshot:
    raw: dict[str, pd.Series]
    release_dated: set[str] = field(default_factory=set)
    is_live: bool = True
    fetched_at: str = ""  # ISO time, Paris

    @property
    def fetched(self) -> pd.Timestamp:
        return pd.Timestamp(self.fetched_at)


def key(settings: dict) -> str:
    data = {k: v for k, v in settings["data"].items() if k in ("provider", "start", "end", "point_in_time", "fred_fallback")}
    data["region"] = settings.get("region", "us")
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:12]


def path(settings: dict) -> Path:
    region = settings.get("region", "us")
    name = f"{settings['data']['provider']}-{region}-{key(settings)}.pkl"
    return resolve(settings["data"]["cache_dir"]) / "snapshots" / name


def now() -> pd.Timestamp:
    return pd.Timestamp.now(tz=TZ)


def load(settings: dict) -> Snapshot | None:
    p = path(settings)
    if not p.exists():
        return None
    try:
        snap = pickle.loads(p.read_bytes())  # written by this app on this machine (as the model cache)
    except Exception:  # an unreadable copy (interrupted write, older format) is as good as none
        return None
    return snap if isinstance(snap, Snapshot) else None


def save(settings: dict, raw: dict[str, pd.Series], release_dated: set[str], is_live: bool) -> Snapshot:
    snap = Snapshot(dict(raw), set(release_dated), bool(is_live), now().isoformat(timespec="seconds"))
    p = path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_bytes(pickle.dumps(snap))
    tmp.replace(p)  # never leave a half-written copy behind
    return snap


def is_today(snap: Snapshot) -> bool:
    return snap.fetched.tz_convert(TZ).date() == now().date()
