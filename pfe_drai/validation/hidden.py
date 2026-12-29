"""Hide-a-crisis test (docs/HIDDEN_CRISIS.md): does the alarm find a crisis it never learned?

Part A: each out-of-sample episode is removed, one at a time, from EVERY training window of every
component (jump, gbm, onset), including the refits made during and after it, and its detection
latency is measured again. Part B: the deepest episode of the training years (before the
out-of-sample period) is removed from every training window, and all out-of-sample episodes
are scored again.

"Removed" means its days, with margins that cover the onset target (a week before the start,
a month after it), are dropped from the rows each model is fitted on. Predictions still read
every day: only what the models learn changes. Nothing is published and no setting changes.
"""

from dataclasses import dataclass

import pandas as pd

from ..models import get_model
from ..models.combined import detector_score
from .episodes import Episode
from .metrics import evaluate, latencies, stress_signal
from .walkforward import refit_cuts


@dataclass
class HiddenResult:
    provider: str
    is_live: bool
    baseline: pd.DataFrame  # latencies of the published walk-forward
    part_a: pd.DataFrame  # one row per out-of-sample episode, hidden alone
    part_b_episode: Episode | None
    part_b: dict | None  # evaluate() with that training episode hidden
    baseline_eval: dict


def hide_mask(index: pd.DatetimeIndex, ep: Episode, settings: dict) -> pd.Series:
    """Days of `ep` and its margins: from horizon + 5 business days before the start to
    `after_start_days` + horizon after the later of its end and start + after_start_days."""
    cfg = settings["models"]["onset"]
    h, after = cfg["horizon_days"], cfg.get("after_start_days") or 21
    start = index.searchsorted(ep.start)
    end = max(index.searchsorted(ep.end, side="right") - 1, start + after)
    lo, hi = max(0, start - h - 5), min(len(index), end + h + 1)
    mask = pd.Series(False, index=index)
    mask.iloc[lo:hi] = True
    return mask


def _component_inputs(p, name: str):
    model = get_model(name, p.settings)
    if model.inputs == "market":
        return p.market.loc[p.scores.index], p.scores, p.onset.loc[p.scores.index]
    return p.features, p.scores, p.labels


def hidden_walk_forward(p, name: str, hide: pd.Series, warmup: int, window: tuple | None = None) -> pd.DataFrame:
    """The component's walk-forward with the `hide` days left out of every fit.

    Blocks whose training window holds no hidden day, or (with `window`) that do not overlap
    it, are taken from the published walk-forward: they would be identical, or are not read.
    """
    base = p.probabilities(name, warmup)
    features, scores, labels = _component_inputs(p, name)
    n = len(scores)
    cuts = refit_cuts(n, p.settings, name, warmup)
    blocks = []
    for cut in cuts:
        end = min(cut + cuts.step, n)
        first, last = scores.index[cut], scores.index[end - 1]
        reuse = not hide.iloc[:cut].any() or (window is not None and (last < window[0] or first > window[1]))
        if reuse:
            blocks.append(base.loc[first:last])
            continue
        keep = ~hide.iloc[:cut].values
        model = get_model(name, p.settings)
        model.fit(features.iloc[:cut][keep], scores.iloc[:cut][keep], labels.iloc[:cut][keep])
        blocks.append(model.predict_proba(features.iloc[:end], scores.iloc[:end]).iloc[cut:end])
    return pd.concat(blocks)


def _score(p, hide: pd.Series, window: tuple | None = None) -> pd.Series:
    combined = get_model("combined", p.settings)
    warmup = p.settings["models"]["combined"]["stack"]["warmup_days"]
    parts = [hidden_walk_forward(p, name, hide, warmup, window) for name in combined.components]
    return detector_score(*parts).loc[p.backtest_start :]


def run_hidden(p) -> HiddenResult:
    settings, cfg = p.settings, p.settings["validation"]
    index = p.scores.index
    base_eval = p.evaluate()
    baseline = base_eval["episodes"]
    signal_of = lambda s: stress_signal(s, cfg["stress_probability_threshold"], cfg["confirm_days"])  # noqa: E731
    ep_cfg = cfg["episodes"]
    margin = pd.tseries.offsets.BDay(ep_cfg["lookback_days"] + ep_cfg["detection_window_days"] + cfg["confirm_days"])

    oos = [e for e in p.episodes if e.start >= p.backtest_start]
    rows = []
    for ep in oos:
        hide = hide_mask(index, ep, settings)
        window = (ep.start - margin, ep.start + margin)
        lat = latencies(signal_of(_score(p, hide, window)), [ep], settings)
        before = baseline.loc[baseline["start"] == ep.start, "latency_days"]
        rows.append(
            {
                "start": ep.start,
                "max_drawdown": ep.max_drawdown,
                "baseline": None if before.empty or pd.isna(before.iloc[0]) else int(before.iloc[0]),
                "hidden": lat["latency_days"].iloc[0] if len(lat) else None,
                "hidden_days": int(hide.sum()),
            }
        )
    part_a = pd.DataFrame(rows)

    train = [e for e in p.episodes if e.start < p.backtest_start]
    part_b_episode, part_b = None, None
    if train:
        part_b_episode = min(train, key=lambda e: e.max_drawdown)
        hide = hide_mask(index, part_b_episode, settings)
        score = _score(p, hide)
        probs = p.probabilities().loc[score.index]
        part_b = evaluate(probs, p.prices["equity"], p.episodes, settings, score=score)
    return HiddenResult(
        provider=p.provider.name,
        is_live=bool(p.provider.is_live),
        baseline=baseline,
        part_a=part_a,
        part_b_episode=part_b_episode,
        part_b=part_b,
        baseline_eval=base_eval,
    )


def decide(res: HiddenResult, settings: dict) -> dict:
    """Pre-registered rule (docs/HIDDEN_CRISIS.md)."""
    limit = settings["validation"]["targets"]["max_median_latency_days"]
    lat = res.part_a["hidden"]
    a_ok = bool(lat.notna().all() and (lat.astype(float) <= limit).all())
    b_ok = None
    if res.part_b is not None:
        b = res.part_b
        t = settings["validation"]["targets"]
        b_ok = bool(
            b["detected"] == b["n_episodes"]
            and b["median_latency_all"] <= limit
            and b["false_positives_per_year"] <= t["max_false_positives_per_year"]
        )
    return {"part_a": a_ok, "part_b": b_ok, "passed": a_ok and b_ok is not False}
