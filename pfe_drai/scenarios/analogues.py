"""Evidence behind the stress-test selection: past days that looked like today, and what followed them.

The library (config/scenarios.yaml) gives each crisis an indicative profile on (stress, growth, inflation).
This module checks that choice against the model's own history:

- `measured_profiles`: where the model's scores actually sat during each crisis window, when the data cover it;
- `analogue_days`: the past days whose (stress, growth, inflation) scores were closest to a given day, kept at least
  `spacing` trading days apart so that one period does not fill the list, with what followed each of them (worst
  equity drawdown and whether a crisis episode started within `horizon` trading days), next to the same figures over
  every past day (the base rate);
- `selection_history`: which crises the ranking kept one week and one month earlier, to show how stable it is.

Scores are point-in-time (expanding z-scores, features/build.py), so each past day is placed with the data known that
day. Everything here is descriptive: a handful of analogue periods is a small sample, not a forecast.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .library import Scenario
from .select import DIMENSIONS, rank_scenarios


def measured_profiles(scores: pd.DataFrame, scenarios: list[Scenario], min_days: int = 5) -> dict[str, dict | None]:
    """Mean model scores over each crisis window, or None when fewer than `min_days` scored days fall inside it."""
    out: dict[str, dict | None] = {}
    for sc in scenarios:
        window = scores.loc[pd.Timestamp(sc.start) : pd.Timestamp(sc.end), list(DIMENSIONS)].dropna()
        out[sc.id] = {d: float(window[d].mean()) for d in DIMENSIONS} | {"days": len(window)} if len(window) >= min_days else None
    return out


def forward_outcomes(equity: pd.Series, episode_starts: list[pd.Timestamp], horizon: int) -> pd.DataFrame:
    """For every day: worst drawdown of equity over the next `horizon` trading days, and whether an episode starts then.

    `episode_follows` is 1.0 or 0.0; the last `horizon` days have no complete outcome and are left NaN.
    """
    eq = equity.dropna()
    values = eq.to_numpy(dtype=float)
    n = len(values)
    worst = np.full(n, np.nan)
    for i in range(n - horizon):
        worst[i] = values[i + 1 : i + 1 + horizon].min() / values[i] - 1
    starts = np.full(n, np.nan)
    positions = eq.index.searchsorted(pd.DatetimeIndex(episode_starts))
    for i in range(n - horizon):
        lo, hi = i + 1, i + horizon
        starts[i] = float(((positions >= lo) & (positions <= hi)).any())
    return pd.DataFrame({"worst_drawdown": worst, "episode_follows": starts}, index=eq.index)


@dataclass
class Analogues:
    date: pd.Timestamp
    table: pd.DataFrame  # one row per analogue day, nearest first
    summary: dict  # analogue figures next to the base rate over every past day with a complete outcome


def analogue_days(
    scores: pd.DataFrame,
    equity: pd.Series,
    episodes: list,
    date,
    scenarios: list[Scenario] | None = None,
    regimes: pd.Series | None = None,
    n: int = 8,
    spacing: int = 63,
    exclude_recent: int = 126,
    horizon: int = 63,
) -> Analogues:
    """The `n` past days closest to `date` on (stress, growth, inflation), at least `spacing` trading days apart.

    Days within `exclude_recent` trading days of `date` are left out (they are close only because they are recent),
    and so are days whose outcome over `horizon` days is not known yet at `date`.
    """
    frame = scores[list(DIMENSIONS)].dropna()
    date = frame.index[frame.index.searchsorted(pd.Timestamp(date), side="right") - 1]
    today = frame.loc[date].to_numpy(dtype=float)
    cut = frame.index.get_loc(date) - max(exclude_recent, horizon)
    past = frame.iloc[: max(cut, 0)]
    outcomes = forward_outcomes(equity, [e.start for e in episodes], horizon).reindex(frame.index)
    if past.empty:
        return Analogues(date, pd.DataFrame(), {})
    distance = pd.Series(np.linalg.norm(past.to_numpy(dtype=float) - today, axis=1), index=past.index).sort_values()
    positions = {d: i for i, d in enumerate(frame.index)}
    chosen: list[pd.Timestamp] = []
    for d in distance.index:
        if all(abs(positions[d] - positions[c]) >= spacing for c in chosen):
            chosen.append(d)
            if len(chosen) == n:
                break
    rows = []
    for d in chosen:
        crisis = _crisis_around(d, scenarios or [], horizon)
        rows.append(
            {
                "date": d,
                **{d_: float(frame.loc[d, d_]) for d_ in DIMENSIONS},
                "distance": float(distance[d]),
                "regime": str(regimes.get(d)) if regimes is not None and d in regimes.index else None,
                "worst_drawdown": float(outcomes.loc[d, "worst_drawdown"]),
                "episode_follows": bool(outcomes.loc[d, "episode_follows"]),
                "crisis": crisis,
            }
        )
    table = pd.DataFrame(rows)
    base = outcomes.loc[past.index].dropna()
    summary = {
        "n": len(table),
        "episode_share": float(table["episode_follows"].mean()),
        "episode_count": int(table["episode_follows"].sum()),
        "base_episode_share": float(base["episode_follows"].mean()),
        "median_drawdown": float(table["worst_drawdown"].median()),
        "base_median_drawdown": float(base["worst_drawdown"].median()),
        "worst_drawdown": float(table["worst_drawdown"].min()),
        "base_days": len(base),
        "horizon": horizon,
        "first": past.index[0],
    }
    return Analogues(date, table, summary)


def _crisis_around(day: pd.Timestamp, scenarios: list[Scenario], horizon: int) -> str | None:
    """The library crisis this day falls in, or that starts within about `horizon` trading days after it."""
    lead = pd.Timedelta(days=int(horizon * 7 / 5))
    for sc in scenarios:
        start, end = pd.Timestamp(sc.start), pd.Timestamp(sc.end)
        if start - lead <= day <= end:
            return sc.id
    return None


def selection_history(
    scenarios: list[Scenario], scores: pd.DataFrame, probabilities: pd.DataFrame, date, top_k: int, lags=(5, 21)
) -> list[dict]:
    """The crises kept on `date` and `lags` trading days earlier, with what entered and left the selection."""
    index = probabilities.index.intersection(scores.index)
    pos = index.searchsorted(pd.Timestamp(date), side="right") - 1

    def kept(i: int) -> list[str]:
        d = index[i]
        return list(rank_scenarios(scenarios, scores.loc[d], probabilities.loc[d]).head(top_k)["id"])

    now = kept(pos)
    out = []
    for lag in lags:
        if pos - lag < 0:
            continue
        then = kept(pos - lag)
        out.append(
            {
                "lag": lag,
                "date": index[pos - lag],
                "kept": then,
                "entered": [i for i in now if i not in then],
                "left": [i for i in then if i not in now],
            }
        )
    return out
