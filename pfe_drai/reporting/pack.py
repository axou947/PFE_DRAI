"""Risk committee note: the document a risk manager puts in the committee file (docs/PACK.md).

One document, three renderings (HTML, PDF, Markdown), built from one dict (`build_pack`):

- an executive summary: four key figures, the key messages of the day and the items for the committee;
1. the market regime: regime probabilities, reference equity index and dimension scores over 12 months, thresholds,
   duration and transition base rates;
2. the drivers: contribution of each input to the scores, the nearest regime change, a market dashboard (levels,
   1-week and 1-month changes, z-scores, historical percentiles);
3. the stress alarm: calibrated P(stress) and detector score over 12 months, alarm status, what moved it, calibration;
4. the historical stress tests of the fund: every scenario of the library, the closest ones in % and in euros, and the
   contribution of each asset class;
5. the reliability of the signal: the published, sealed record (never recomputed), the out-of-sample backtest as
   published and as recomputed on this note's data, a calibration diagram;
6. the other zones monitored; 7. the committee's decisions and sign-off; 8. method, limits, glossary, disclaimers.

Where the numbers come from: the reading of the day, the history, the scenarios and their impacts come from the
pipeline (the same calls as the dashboard and `build_note`); the live record, the scorecard and the other regions are
read from track_record/ as published.

The HTML is self-contained (inline CSS and SVG, no script) and holds no build time, so the same inputs give the same
file and the same SHA-256, printed in the footer of every page. The PDF embeds the Inter typeface (SIL Open Font
License, pfe_drai/reporting/fonts/) and draws the same SVG charts; its creation date is fixed, so it is reproducible too.
"""

from __future__ import annotations

import hashlib
import html
import io
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import resolve
from ..explain import WEEK, explain, sentences
from ..features import DIMENSIONS
from ..features.build import align, raw_features
from ..i18n import fmt_date, fmt_eur, fmt_num, fmt_pct, t
from ..outlook import outlook
from ..outlook import sentences as outlook_sentences
from ..publish import board as _board
from ..publish import replay as _replay
from ..publish.page import EXPERIMENTAL, _live_track
from ..publish.record import find_backtest, read_live
from ..scenarios import Fund, impact_table, load_funds, load_library, rank_scenarios
from ..validation import stress_signal
from . import charts
from .note import build_note

MONTH = 21  # market days
HISTORY_DAYS = 252  # 12 months of market days on the history charts
FONTS = Path(__file__).resolve().parent / "fonts"

# Trade calls a generic market-risk document must never make (the disclaimer "not a buy or sell recommendation" may say
# "buy"/"sell"): checked by the tests in both languages.
FORBIDDEN = (
    "achetez",
    "vendez",
    "réduisez votre exposition",
    "nous recommandons",
    "you should buy",
    "you should sell",
    "reduce your exposure",
    "we recommend",
)

# Market dashboard: per input, the factor from its own unit to the displayed one, the unit of the level, the unit of
# its changes and the decimals. Inputs a zone does not have (features.drop) are left out.
MONITOR = {
    "vix_level": (1.0, "pts", "pts", 1),
    "realised_vol": (100.0, "%", "pts", 1),
    "credit_stress": (100.0, "pts", "pts", 1),
    "drawdown": (-100.0, "%", "pts", 1),
    "equity_momentum": (100.0, "%", "pts", 1),
    "curve_slope": (100.0, "bp", "bp", 0),
    "industrial_production": (100.0, "%", "pts", 1),
    "jobless_claims": (-100.0, "%", "pts", 1),
    "cpi_inflation": (100.0, "%", "pts", 2),
    "breakeven_level": (1.0, "%", "bp", 2),
    "breakeven_change": (100.0, "bp", "bp", 0),
    "short_rate_change": (100.0, "bp", "bp", 0),
}
DIM_COLORS = {"stress": "#2a78d6", "growth": "#eb6834", "inflation": "#1baf7a"}  # theme.LIGHT.dims


def _committee_points(regime: str, alarm_on: bool, lang: str) -> list[str]:
    """The same points as the public page's bulletin: process items for the committee, never trades."""
    points = [t("bul.do.alarm", lang)] if alarm_on and regime != "stress" else []
    n = 1
    while t(f"bul.do.{regime}.{n}", lang) != f"bul.do.{regime}.{n}":
        points.append(t(f"bul.do.{regime}.{n}", lang))
        n += 1
    return points


def _floats(series: pd.Series) -> list[float]:
    return [round(float(v), 4) if v == v else float("nan") for v in series]


def _history(pipeline, model: str, date: pd.Timestamp, days: int = HISTORY_DAYS) -> dict:
    """The last `days` market days up to `date`: regime probabilities, alarm, dimension scores, equity index."""
    settings = pipeline.settings
    probs = pipeline.probabilities(model).loc[:date]
    window = probs.index[-days:]
    probs = probs.loc[window]
    cfg = settings["validation"]
    score = pipeline.alarm_score(model).loc[:date]
    signal = stress_signal(score, cfg["stress_probability_threshold"], cfg["confirm_days"]).reindex(window).fillna(False)
    equity = pipeline.prices["equity"].reindex(window)
    base = equity.dropna().iloc[0] if equity.notna().any() else np.nan
    return {
        "dates": [d.date().isoformat() for d in window],
        "probabilities": {r: _floats(probs[r]) for r in settings["regimes"]["order"]},
        "regime": [str(r) for r in probs.idxmax(axis=1)],
        "p_stress": _floats(probs["stress"]),
        "detector": _floats(score.reindex(window)),
        "alarm": [bool(a) for a in signal],
        "scores": {d: _floats(pipeline.scores[d].reindex(window)) for d in DIMENSIONS},
        "equity": _floats(equity / base * 100),
    }


def _monitor(pipeline, date: pd.Timestamp) -> list[dict]:
    """Market dashboard rows: level, 1-week and 1-month change in display units, z-score and historical percentile."""
    prices = align(pipeline.raw, pipeline.settings["data"].get("publication_lag_days", {}), pipeline.provider.release_dated)
    raw = raw_features(prices)
    spread = "credit_spread" in prices
    rows = []
    for f, (factor, unit, change_unit, digits) in MONITOR.items():
        if f not in pipeline.features.columns:
            continue
        x = (raw[f] * factor).loc[:date].dropna()
        if len(x) < MONTH + 1 or x.index[-1] < date - pd.Timedelta(days=45):
            continue
        if f == "credit_stress" and spread:
            unit, change_unit, digits = "bp", "bp", 0
            x = raw[f].loc[:date].dropna() * 100.0
        level = float(x.iloc[-1])
        rows.append(
            {
                "feature": f,
                "dimension": pipeline.settings["features"].get("dimensions", {}).get(f) or _dimension(f),
                "level": level,
                "week": level - float(x.iloc[-1 - WEEK]),
                "month": level - float(x.iloc[-1 - MONTH]),
                "z": float(pipeline.features.at[date, f]) if date in pipeline.features.index else float("nan"),
                "percentile": float((x <= level).mean()),
                "unit": unit,
                "change_unit": change_unit,
                "digits": digits,
                "spread": f == "credit_stress" and spread,
            }
        )
    return rows


def _dimension(feature: str) -> str:
    from ..features import FEATURES

    return FEATURES[feature]


def build_pack(
    pipeline,
    lang: str = "fr",
    model: str | None = None,
    fund: Fund | None = None,
    date=None,
    top_k: int | None = None,
    aum: float | None = None,
    records_dir: Path | None = None,
) -> dict:
    """Everything the note shows, as plain data. `aum`: fund assets in euros (impacts then also in euros)."""
    settings = pipeline.settings
    state = pipeline.state(model, date)
    model, day = state.model, state.date
    exp = explain(pipeline, model, day)
    note = build_note(pipeline, lang, model, fund=fund, date=day, top_k=top_k, aum=aum, explanation=exp)
    top_k = top_k or settings["scenarios"]["top_k"]
    assets, scenarios = load_library(settings)
    fund = fund or load_funds(settings)[1]
    ranking = rank_scenarios(scenarios, pd.Series(state.scores), pd.Series(state.probabilities)).head(top_k)
    selected = list(ranking["id"])
    impacts = impact_table(fund, scenarios, [s.id for s in scenarios]).set_index("id")
    by_id = {s.id: s for s in scenarios}
    name = lambda sc: sc.name.get(lang, sc.name["fr"])  # noqa: E731

    # Contribution of each asset class to each selected scenario's loss, in % of the fund.
    contrib = []
    for a in assets:
        if fund.weights.get(a, 0.0) <= 0:
            continue
        cells = [float(impacts.loc[i, a]) for i in selected]
        contrib.append({"asset": t(f"asset.{a}", lang), "weight": fmt_pct(fund.weights[a], lang), "cells": cells})
    totals = [float(impacts.loc[i, "total"]) for i in selected]
    library = sorted(
        (
            {
                "id": sc.id,
                "name": name(sc),
                "period": f"{fmt_date(sc.start, lang)} – {fmt_date(sc.end, lang)}",
                "regime": sc.regime,
                "total": float(impacts.loc[sc.id, "total"]),
                "selected": sc.id in selected,
            }
            for sc in scenarios
        ),
        key=lambda r: r["total"],
    )
    worst_assets, worst_cells = [], []
    for i in selected:
        cells = {a: float(impacts.loc[i, a]) for a in assets if fund.weights.get(a, 0.0) > 0}
        worst = min(cells, key=cells.get) if cells else None
        worst_assets.append(worst)
        worst_cells.append(cells[worst] if worst else 0.0)

    records = Path(records_dir) if records_dir else resolve(settings["publish"]["dir"])
    live = read_live(records)
    zone = settings.get("region") or "us"
    us = zone == "us"
    # The live scorecard scores the US publication only: another zone shows its own bulletins, never the US score.
    card = _board.read_scorecard(settings, records) if us else None
    track = _live_track({"unscored": True}, card) if us else None
    storms = _replay.live_episodes(card)
    found = find_backtest(records, settings)
    bt = found[1] if found else None
    board = _board.board(settings, records) if us else _board.board()
    regions = [r for r in board.get("regions", []) if r.get("date") and r.get("region") != zone]
    metrics = pipeline.evaluate(model)
    cal = pipeline.calibration(model, day)
    rel = cal.get("reliability")
    probs = pipeline.probabilities(model).loc[:day]
    p_month = float(probs["stress"].iloc[-1 - MONTH]) if len(probs) > MONTH else None
    out = outlook(pipeline, model, day)
    regime = state.regime
    return {
        "lang": lang,
        "note": note,
        "zone": zone,
        "date": day.date().isoformat(),
        "model": model,
        "regime": regime,
        "weather": t(f"weather.{regime}", lang),
        "colors": dict(settings["regimes"]["colors"]),
        "experimental": t(f"experimental.{regime}", lang) if regime in EXPERIMENTAL else "",
        "probabilities": state.probabilities,
        "previous": state.previous,
        "p_stress_month_ago": p_month,
        "early": state.early_warning,
        "alarm": state.alarm,
        "alarm_on": bool(state.alarm["on"]),
        "points": _committee_points(regime, bool(state.alarm["on"]), lang),
        "fund_name": fund.name.get(lang, fund.id),
        "fund_weights": [
            (t(f"asset.{a}", lang), float(fund.weights.get(a, 0.0))) for a in assets if fund.weights.get(a, 0.0) > 0
        ],
        "aum": aum,
        "scenario_names": [name(by_id[i]) for i in selected],
        "totals": totals,
        "worst_assets": [t(f"asset.{a}", lang) if a else "" for a in worst_assets],
        "worst_cells": worst_cells,
        "contrib": contrib,
        "library": library,
        "explain": exp,
        "outlook": out,
        "history": _history(pipeline, model, day),
        "monitor": _monitor(pipeline, day),
        "thresholds": {d: exp["dimensions"][d]["threshold"] for d in DIMENSIONS},
        "calibration": {
            "n_days": cal.get("n_days", 0),
            "brier": cal.get("brier"),
            "ece": cal.get("ece"),
            "brier_skill": cal.get("brier_skill"),
            "base_rate": cal.get("base_rate"),
            "reliability": [] if rel is None else rel.to_dict("records"),
        },
        "metrics": {
            "start": probs.index[0].date().isoformat(),
            "end": day.date().isoformat(),
            "detected": metrics["detected"],
            "episodes": metrics["n_episodes"],
            "median_latency": metrics["median_latency"],
            "fp": metrics["false_positives_per_year"],
            "switches": metrics.get("switches_per_year"),
        },
        "live": {
            "days": len(live.entries),
            "first": live.first,
            "last": live.last["date"] if live.entries else None,
            "chain_ok": live.chain_ok,
            "anchored": sum(e["ots"] == "bitcoin" for e in live.entries),
            "track": track,
            "storms": storms,
            "series": [(e["date"], e.get("p_stress"), bool(e.get("alarm_on"))) for e in live.entries if e.get("regime")],
        },
        "backtest": None
        if bt is None
        else {
            "start": bt["period"]["start"],
            "end": bt["period"]["end"],
            "detected": bt["metrics"]["detected"],
            "episodes": bt["metrics"]["n_episodes"],
            "median_latency": bt["metrics"].get("median_latency"),
            "fp": bt["metrics"].get("false_positives_per_year"),
            "brier": bt["metrics"].get("brier_stress", bt["metrics"].get("brier")),
            "model_version": bt.get("model_version"),
        },
        "regions": [
            {
                "name": t(f"board.name.{r['region']}", lang),
                "date": r["date"],
                "weather": t(f"weather.{r['regime']}", lang),
                "regime": r["regime"],
                "alarm_on": bool(r.get("alarm_on")),
                "alarm_since": r.get("alarm_since"),
            }
            for r in regions
        ],
    }


# ---------------------------------------------------------------- numbers and words
def _sep(lang: str) -> str:
    return " : " if lang == "fr" else ": "


def _pts(value: float, lang: str, digits: int = 0) -> str:
    """A change of a probability, in percentage points: '+3 pts' / '+3 pts'."""
    v = value * 100
    text = f"{v:+.{digits}f}".replace("-", "−")
    text = text.replace(".", ",") if lang == "fr" else text
    return f"{text} {t('cn.unit.pt' if abs(round(v, digits)) < 2 else 'cn.unit.pts', lang)}"


def _signed(value: float, lang: str, digits: int = 2) -> str:
    value = 0.0 if round(value, digits) == 0 else value
    return fmt_num(value, lang, digits).replace("-", "−")


def _unit(unit: str, lang: str) -> str:
    return t(f"cn.unit.{unit}", lang)


def _level(row: dict, lang: str) -> str:
    v = f"{row['level']:.{row['digits']}f}".replace("-", "−")
    v = v.replace(".", ",") if lang == "fr" else v
    sep = "" if row["unit"] == "%" and lang == "en" else " "
    return f"{v}{sep}{_unit(row['unit'], lang)}"


def _change(value: float, row: dict, lang: str) -> str:
    digits = row["digits"] if row["change_unit"] != "bp" else 0
    value = 0.0 if round(value, digits) == 0 else value  # no '−0' for a change that rounds to nothing
    v = f"{value:+.{digits}f}".replace("-", "−")
    return (v.replace(".", ",") if lang == "fr" else v) + " " + _unit(row["change_unit"], lang)


def _money(value: float, pack: dict) -> str:
    return fmt_eur(value * pack["aum"], pack["lang"]).replace("-", "−") if pack["aum"] else ""


def _loss(value: float, pack: dict, digits: int = 1) -> str:
    return fmt_pct(value, pack["lang"], digits).replace("-", "−")


def _days_label(n: int, lang: str) -> str:
    return t("cn.session" if n == 1 else "cn.sessions", lang, n=n)


def text(pack: dict) -> dict:
    """Every sentence and table row of the note once, for the three renderers."""
    lang, note = pack["lang"], pack["note"]
    reg = lambda r: t(f"regime.{r}", lang)  # noqa: E731
    exp, out = pack["explain"], pack["outlook"]
    regime, prev = pack["regime"], pack["previous"]
    p_now = pack["probabilities"][regime]
    p_stress = pack["probabilities"]["stress"]
    alarm = pack["alarm"]

    # ---- key figures
    kpis = [
        {
            "label": t("cn.kpi.regime", lang),
            "value": f"{reg(regime)}",
            "sub": t("cn.kpi.regime_sub", lang, weather=pack["weather"], prob=fmt_pct(p_now, lang)),
            "tone": regime,
        },
        {
            "label": t("cn.kpi.pstress", lang),
            "value": fmt_pct(p_stress, lang),
            "sub": t(
                "cn.kpi.pstress_sub",
                lang,
                week=_pts(p_stress - prev["probabilities"]["stress"], lang),
                month=_pts(p_stress - pack["p_stress_month_ago"], lang) if pack["p_stress_month_ago"] is not None else "n/a",
            ),
            "tone": "neutral",
        },
        {
            "label": t("cn.kpi.alarm", lang),
            "value": t("cn.kpi.alarm_on" if alarm["on"] else "cn.kpi.alarm_off", lang),
            "sub": (
                t("cn.kpi.alarm_since", lang, date=fmt_date(alarm["since"], lang)) + " · "
                if alarm["on"] and alarm.get("since")
                else ""
            )
            + t("cn.kpi.alarm_sub", lang, score=fmt_pct(alarm["score"], lang), threshold=fmt_pct(alarm["threshold"], lang)),
            "tone": "alarm" if alarm["on"] else "calm",
        },
    ]
    worst_i = min(range(len(pack["totals"])), key=lambda i: pack["totals"][i]) if pack["totals"] else None
    if worst_i is not None:
        loss = pack["totals"][worst_i]
        kpis.append(
            {
                "label": t("cn.kpi.worst", lang),
                "value": _loss(loss, pack) + (f" · {_money(loss, pack)}" if pack["aum"] else ""),
                "sub": pack["scenario_names"][worst_i],
                "tone": "neutral",
            }
        )

    # ---- key messages
    cur = out["current"]
    if prev["regime"] != regime:
        km = [
            t(
                "cn.km.regime_changed",
                lang,
                old=reg(prev["regime"]),
                new=reg(regime),
                weather=pack["weather"],
                prob=fmt_pct(p_now, lang),
            )
        ]
    else:
        km = [
            t(
                "cn.km.regime",
                lang,
                regime=reg(regime),
                weather=pack["weather"],
                prob=fmt_pct(p_now, lang),
                delta=_pts(p_now - prev["probabilities"][regime], lang),
                since=fmt_date(cur["start"], lang),
                days=_days_label(cur["market_days"], lang),
            )
        ]
    km.append(
        t(
            "cn.km.alarm_on" if alarm["on"] else "cn.km.alarm_off",
            lang,
            since=fmt_date(alarm["since"], lang) if alarm.get("since") else "",
            score=fmt_pct(alarm["score"], lang),
            threshold=fmt_pct(alarm["threshold"], lang),
            p=fmt_pct(p_stress, lang),
            delta=_pts(p_stress - prev["probabilities"]["stress"], lang),
        )
    )
    dims = exp["dimensions"]
    top = max(
        ((d, r) for d in DIMENSIONS for r in dims[d]["contributions"]),
        key=lambda dr: abs(dr[1]["contribution"]),
    )
    km.append(
        t(
            "cn.km.scores",
            lang,
            stress=_signed(dims["stress"]["score"], lang),
            growth=_signed(dims["growth"]["score"], lang),
            inflation=_signed(dims["inflation"]["score"], lang),
            d_stress=_signed(dims["stress"]["change_month"], lang),
            d_growth=_signed(dims["growth"]["change_month"], lang),
            d_inflation=_signed(dims["inflation"]["change_month"], lang),
            feature=t(f"feature.{top[1]['feature']}", lang),
            contrib=_signed(top[1]["contribution"], lang),
            dim=t(f"dimension.{top[0]}", lang).lower(),
        )
    )
    words = sentences(exp, lang)
    if words["model"]:  # the model shows a regime the rule does not give on today's scores: say it up front
        rule = exp["rule"]["label"]
        km.insert(1, t("cn.km.model_differs", lang, regime=reg(regime), rule=reg(rule)))
    km.append(words["nearest"])
    regime_text = " ".join([note["summary"], words["rule"]] + ([t("cn.model_differs_why", lang)] if words["model"] else []))
    if worst_i is not None:
        loss = pack["totals"][worst_i]
        eur = f" ({_money(loss, pack)})" if pack["aum"] else ""
        km.append(
            t(
                "cn.km.stress_test",
                lang,
                n=len(pack["totals"]),
                loss=_loss(loss, pack),
                eur=eur,
                scenario=pack["scenario_names"][worst_i],
                asset=pack["worst_assets"][worst_i],
                contrib=_pts(pack["worst_cells"][worst_i], lang, 1),
            )
        )
        lib = pack["library"][0]
        if not lib["selected"]:
            eur = f" ({_money(lib['total'], pack)})" if pack["aum"] else ""
            km.append(
                t("cn.km.library", lang, n=len(pack["library"]), loss=_loss(lib["total"], pack), eur=eur, scenario=lib["name"])
            )
    km.append(_signal_line(pack))

    # ---- dimensions table
    dim_rows = []
    for d in DIMENSIONS:
        info = dims[d]
        gap = info["score"] - info["threshold"]
        dim_rows.append(
            [
                t(f"dimension.{d}", lang),
                _signed(info["score"], lang),
                _signed(info["change_week"], lang),
                _signed(info["change_month"], lang),
                _signed(info["threshold"], lang),
                _signed(gap, lang),
                t("cn.status.crossed" if info["crossed"] else "cn.status.not", lang),
            ]
        )

    # ---- outlook
    o = outlook_sentences(out, lang)
    outlook_lines = [o["so_far"], o["usual"]] + ([o["reached"]] if o["reached"] else []) + [o["next"]] + o["notes"]

    # ---- market dashboard
    monitor = [
        [
            t(f"cn.mon.{'credit_spread' if r['spread'] else r['feature']}", lang),
            t(f"dimension.{r['dimension']}", lang),
            _level(r, lang),
            _change(r["week"], r, lang),
            _change(r["month"], r, lang),
            _signed(r["z"], lang) if r["z"] == r["z"] else "n/a",
            fmt_pct(r["percentile"], lang),
        ]
        for r in pack["monitor"]
    ]

    # ---- alarm
    early = pack["early"]
    alarm_rows = [
        [t("cn.alarm.status", lang), t("cn.kpi.alarm_on" if alarm["on"] else "cn.kpi.alarm_off", lang)],
        [t("cn.alarm.score", lang), fmt_pct(alarm["score"], lang)],
        [
            t("cn.alarm.threshold", lang),
            t("cn.alarm.threshold_v", lang, threshold=fmt_pct(alarm["threshold"], lang), n=alarm["confirm_days"]),
        ],
        [t("cn.alarm.since", lang), fmt_date(alarm["since"], lang) if alarm.get("since") else "–"],
        [t("cn.alarm.p_stress", lang), fmt_pct(p_stress, lang)],
    ]
    if early:
        alarm_rows.append([t("cn.alarm.early", lang), fmt_pct(early["stress"], lang)])
    alarm_lines = [x for x in (words["alarm"], words["occlusion"]) if x] + words["occlusion_items"]
    cal = pack["calibration"]
    if cal["n_days"] and cal["brier"] == cal["brier"]:
        skill = cal.get("brier_skill")
        alarm_lines.append(
            t(
                "cn.calibration",
                lang,
                days=cal["n_days"],
                brier=f"{cal['brier']:.3f}".replace(".", "," if lang == "fr" else "."),
                ece=f"{cal['ece']:.3f}".replace(".", "," if lang == "fr" else "."),
                base=fmt_pct(cal["base_rate"], lang, 1),
                skill=f"{skill:.2f}".replace(".", "," if lang == "fr" else ".")
                if skill is not None and skill == skill
                else "n/a",
            )
        )

    # ---- stress tests
    aum = bool(pack["aum"])
    scen_rows = [
        [s["name"], s["period"], s["regime"], s["relevance"], _loss(v, pack)] + ([_money(v, pack)] if aum else [])
        for s, v in zip(note["scenarios"], pack["totals"], strict=True)
    ]
    contrib_rows = [[c["asset"], c["weight"]] + [_loss(v, pack, 2) for v in c["cells"]] for c in pack["contrib"]]
    contrib_rows.append([t("pack.total", lang), "100 %" if lang == "fr" else "100%"] + [_loss(v, pack) for v in pack["totals"]])
    allocation = ", ".join(f"{a} {fmt_pct(w, lang)}" for a, w in pack["fund_weights"])

    # ---- reliability
    trust = _trust(pack)
    m, bt = pack["metrics"], pack["backtest"]

    def num(v, d=2):
        return "n/a" if v is None or v != v else f"{v:.{d}f}".replace(".", "," if lang == "fr" else ".")

    def lat(v):
        if v is None or v != v:
            return "n/a"
        return t("cn.lat", lang, n=f"{abs(v):.0f}", side=t("cn.before" if v <= 0 else "cn.after", lang))

    backtest_rows = [
        [t("cn.bt.period", lang), f"{bt['start'][:4]}–{bt['end'][:4]}" if bt else "–", f"{m['start'][:4]}–{m['end'][:4]}"],
        [
            t("cn.bt.detected", lang),
            f"{bt['detected']} / {bt['episodes']}" if bt else "–",
            f"{m['detected']} / {m['episodes']}",
        ],
        [t("cn.bt.latency", lang), lat(bt["median_latency"]) if bt else "–", lat(m["median_latency"])],
        [t("cn.bt.fp", lang), num(bt["fp"]) if bt else "–", num(m["fp"])],
        [t("cn.bt.brier", lang), num(bt.get("brier"), 3) if bt else "–", num(cal.get("brier"), 3)],
    ]
    if m.get("switches") is not None:
        backtest_rows.append([t("cn.bt.switches", lang), "–", num(m["switches"], 1)])

    # ---- other zones
    region_rows = [
        [
            r["name"],
            fmt_date(r["date"], lang),
            f"{reg(r['regime'])} (« {r['weather']} »)" if lang == "fr" else f"{reg(r['regime'])} (“{r['weather']}”)",
            t("cn.region.on", lang, date=fmt_date(r["alarm_since"], lang))
            if r["alarm_on"] and r["alarm_since"]
            else t("cn.kpi.alarm_on" if r["alarm_on"] else "cn.kpi.alarm_off", lang),
        ]
        for r in pack["regions"]
    ]
    zone = t(f"board.name.{pack['zone']}", lang)
    return {
        "title": t("note.title", lang),
        "classification": t("cn.classification", lang),
        "ref": t("cn.ref", lang, ref=f"VIG-{pack['zone'].upper()}-{pack['date'].replace('-', '')}"),
        "meta": [
            t("cn.meta.date", lang, date=fmt_date(pack["date"], lang)),
            t("cn.meta.zone", lang, zone=zone),
            note["fund"],
            t("cn.meta.model", lang, model=t(f"model.{pack['model']}", lang)),
        ],
        "kpis": kpis,
        "key": km,
        "regime_text": regime_text,
        "dims": dim_rows,
        "outlook": outlook_lines,
        "outlook_caveat": o["caveat"],
        "monitor": monitor,
        # Section 1 already says when the model and the rule differ: the drivers list starts with the rule alone.
        "why": [words["rule"]] + note["why"][1:] if words["model"] else note["why"],
        "alarm_rows": alarm_rows,
        "alarm_lines": alarm_lines,
        "scen_rows": scen_rows,
        "contrib_rows": contrib_rows,
        "allocation": t("cn.allocation", lang, fund=pack["fund_name"], weights=allocation),
        "trust": trust,
        "backtest": backtest_rows,
        "regions": region_rows,
        "glossary": [(t(f"cn.gl.{k}", lang), t(f"cn.gl.{k}.d", lang)) for k in GLOSSARY],
        "regime_defs": [
            (
                f"{reg(r)} (« {t(f'weather.{r}', lang)} »)" if lang == "fr" else f"{reg(r)} (“{t(f'weather.{r}', lang)}”)",
                t(f"regime.{r}.desc", lang),
            )
            for r in ("expansion", "overheating", "slowdown", "stress")
        ],
    }


GLOSSARY = ("p_stress", "detector", "alarm", "walkforward", "latency", "false_alarm", "brier", "ece", "relevance", "z")


def _signal_line(pack: dict) -> str:
    lang, track, bt = pack["lang"], pack["live"]["track"], pack["backtest"]
    m = bt or pack["metrics"]
    lat = m["median_latency"]
    parts = t(
        "cn.km.signal",
        lang,
        k=m["detected"],
        n=m["episodes"],
        start=m["start"][:4],
        end=m["end"][:4],
        lat="n/a" if lat is None or lat != lat else f"{abs(lat):.0f}",
        side=t("cn.before" if (lat or 0) <= 0 else "cn.after", lang),
        fp=f"{m['fp']:.2f}".replace(".", "," if lang == "fr" else "."),
    )
    if track is not None:
        if track["detected"]:
            n = abs(int(track["median_latency"]))
            parts += " " + t(
                "cn.km.live",
                lang,
                k=track["detected"],
                n=track["episodes"],
                days=_days_label(n, lang),
                side=t("cn.before" if track["median_latency"] <= 0 else "cn.after", lang),
                fa=track["false_alarms"],
                first=fmt_date(pack["live"]["first"], lang),
            )
        else:
            parts += " " + t("cn.km.live_none", lang, fa=track["false_alarms"], first=fmt_date(pack["live"]["first"], lang))
    return parts


def _trust(pack: dict) -> list[str]:
    """The published record, as published: days, hash chain, live episodes, false alarms, published backtest."""
    lang, live = pack["lang"], pack["live"]
    track, bt = live["track"], pack["backtest"]
    if live["days"]:
        trust = [t("pack.trust.days", lang, n=live["days"], first=fmt_date(live["first"], lang))]
        key = "pack.trust.chain_ok" if live["chain_ok"] else "pack.trust.chain_ko"
        trust.append(t(key, lang, n=live["anchored"], total=live["days"]))
    else:
        trust = [t("bul.empty", lang)]
    if track is not None:
        if track["detected"]:
            lat = track["median_latency"]
            n = abs(int(lat))
            days = f"{n} {t('bul.day' if n <= 1 else 'bul.days', lang)}"
            trust.append(
                t(
                    "pack.trust.live_ahead" if lat <= 0 else "pack.trust.live_late",
                    lang,
                    k=track["detected"],
                    n=track["episodes"],
                    days=days,
                )
            )
        else:
            trust.append(t("pack.trust.live_none", lang))
        trust.append(t("pack.trust.false", lang, n=track["false_alarms"]))
    if bt is not None:
        lat = bt["median_latency"]
        trust.append(
            t(
                "pack.trust.backtest",
                lang,
                k=bt["detected"],
                n=bt["episodes"],
                start=bt["start"][:4],
                end=bt["end"][:4],
                days="–" if lat is None else f"{abs(lat):.0f}",
                fp=f"{bt['fp']:.2f}".replace(".", "," if lang == "fr" else "."),
            )
        )
    trust.append(t("pack.trust.caveat", lang))
    return trust


# ---------------------------------------------------------------- charts
def figures(pack: dict) -> dict[str, str]:
    """The note's charts as SVG strings (empty string when there is too little data to draw one)."""
    lang, h = pack["lang"], pack["history"]
    dates = [pd.Timestamp(d) for d in h["dates"]]
    reg = lambda r: t(f"regime.{r}", lang)  # noqa: E731
    colors = pack["colors"]
    order = list(h["probabilities"])
    out = {}
    if len(dates) < 2:
        return {k: "" for k in ("probs", "equity", "dims", "contrib", "alarm", "library", "live", "reliability")}
    pct = charts.pct_axis(lang)
    out["probs"] = charts.stacked_probabilities(
        dates, [(reg(r), colors.get(r, "#888"), h["probabilities"][r]) for r in order], lang, t("cn.chart.probs", lang)
    )
    # Equity index (base 100) with the displayed regime as bands, one colour per regime.
    bands = [
        (a, b, colors.get(r, "#888"), 0.16) for a, b, r in charts._Frame(len(dates), 1, 1, 0, 0, 0, 0, 0, 1).runs(h["regime"])
    ]
    eq = [v for v in h["equity"] if v == v]
    if eq:
        lo, hi = min(eq), max(eq)
        step = charts._nice_step(hi - lo) if hi > lo else 1.0
        step = max(step, 2.5)
        lo_t, hi_t = step * np.floor(lo / step), step * np.ceil(hi / step)
        ticks = list(np.arange(lo_t, hi_t + step / 2, step))
        legend = [(reg(r), colors.get(r, "#888"), "square") for r in order if r in set(h["regime"])]
        out["equity"] = charts.lines(
            dates,
            [{"name": t("cn.chart.equity_series", lang), "color": "#1d1d1b", "values": h["equity"], "width": 1.8}],
            lang,
            t("cn.chart.equity", lang),
            lo_t,
            hi_t,
            ticks,
            lambda v: f"{v:.0f}",
            bands=bands,
            height=180,
            legend=legend,
            end_value=lambda v: f"{v:.1f}".replace(".", "," if lang == "fr" else "."),
        )
    else:
        out["equity"] = ""
    out["dims"] = charts.small_multiples(
        dates,
        [
            {
                "name": t(f"dimension.{d}", lang),
                "color": DIM_COLORS[d],
                "values": h["scores"][d],
                "threshold": pack["thresholds"][d],
            }
            for d in DIMENSIONS
        ],
        lang,
        t("cn.chart.dims", lang),
    )
    rows = []
    for d in DIMENSIONS:
        first = True
        score = _signed(pack["explain"]["dimensions"][d]["score"], lang)
        for r in pack["explain"]["dimensions"][d]["contributions"]:
            rows.append(
                {
                    "label": t(f"feature.{r['feature']}", lang),
                    "value": r["contribution"],
                    "color": DIM_COLORS[d],
                    "group": f"{t(f'dimension.{d}', lang)} · {t('cn.score', lang)} {score}" if first else None,
                    "note": t("cn.z", lang, z=_signed(r["z"], lang)),
                    "title": f"z = {r['z']:+.2f} · w = {r['weight']:.2f}",
                }
            )
            first = False
    out["contrib"] = charts.bars(
        rows, lang, t("cn.chart.contrib", lang), lambda v: _signed(v, lang), label_width=270, groups=True, note_width=60
    )
    alarm_bands = [(a, b, charts.ALARM, 0.13) for a, b, _ in charts._Frame(len(dates), 1, 1, 0, 0, 0, 0, 0, 1).runs(h["alarm"])]
    thr = pack["alarm"]["threshold"]
    out["alarm"] = charts.lines(
        dates,
        [
            {
                "name": t("cn.chart.p_stress", lang),
                "color": colors.get("stress", "#4a3aa7"),
                "values": h["p_stress"],
                "width": 2.2,
            },
            {"name": t("cn.chart.detector", lang), "color": "#8a8983", "values": h["detector"], "width": 1.4},
        ],
        lang,
        t("cn.chart.alarm", lang),
        0.0,
        1.0,
        [0, 0.25, 0.5, 0.75, 1],
        pct,
        bands=alarm_bands,
        hlines=[{"value": thr, "color": charts.ALARM, "label": t("cn.chart.threshold", lang, threshold=fmt_pct(thr, lang))}],
        legend=[
            (t("cn.chart.p_stress", lang), colors.get("stress", "#4a3aa7"), "line"),
            (t("cn.chart.detector", lang), "#8a8983", "line"),
            (t("cn.chart.alarm_days", lang), "#f2c4c1", "square"),
        ],
        end_value=lambda v: fmt_pct(v, lang),
    )
    lib_rows = [
        {
            "label": r["name"],
            "value": r["total"],
            "color": colors.get(r["regime"], "#888") if r["selected"] else charts.NEUTRAL,
            "bold": r["selected"],
            "note": _money(r["total"], pack) if pack["aum"] else "",
            "title": f"{r['name']} · {r['period']} · {reg(r['regime'])}",
        }
        for r in pack["library"]
    ]
    out["library"] = charts.bars(
        lib_rows,
        lang,
        t("cn.chart.library", lang),
        lambda v: _loss(v, pack),
        label_width=300,
        note_width=70 if pack["aum"] else 0,
    )
    series = [(d, p, a) for d, p, a in pack["live"]["series"] if p is not None]
    if len(series) >= 2:
        ld = [pd.Timestamp(d) for d, _, _ in series]
        live_bands = [
            (a, b, charts.ALARM, 0.13)
            for a, b, _ in charts._Frame(len(ld), 1, 1, 0, 0, 0, 0, 0, 1).runs([x for _, _, x in series])
        ]
        out["live"] = charts.lines(
            ld,
            [
                {
                    "name": t("cn.chart.published", lang),
                    "color": colors.get("stress", "#4a3aa7"),
                    "values": [p for _, p, _ in series],
                }
            ],
            lang,
            t("cn.chart.live", lang),
            0.0,
            1.0,
            [0, 0.25, 0.5, 0.75, 1],
            pct,
            bands=live_bands,
            hlines=[{"value": thr, "color": charts.ALARM, "label": t("cn.chart.threshold", lang, threshold=fmt_pct(thr, lang))}],
            height=190,
            end_value=lambda v: fmt_pct(v, lang),
        )
    else:
        out["live"] = ""
    rel = [r for r in pack["calibration"]["reliability"] if r.get("count")]
    out["reliability"] = (
        charts.reliability(
            rel,
            lang,
            t("cn.chart.reliability", lang),
            colors.get("stress", "#4a3aa7"),
            t("cn.chart.rel_x", lang),
            t("cn.chart.rel_y", lang),
        )
        if len(rel) >= 2
        else ""
    )
    return out


# ---------------------------------------------------------------- HTML
CSS = """:root{--ink:#1d1d1b;--muted:#6b6a66;--line:#e3e2dd;--soft:#f6f5f1;--navy:#0b1f3a;--accent:#2a78d6}
html{background:#e9e7e1}body{margin:0;padding:24px 12px;color:var(--ink);
font:14px/1.5 Inter,"Segoe UI",system-ui,-apple-system,Arial,sans-serif;font-variant-numeric:tabular-nums}
.sheet{max-width:880px;margin:0 auto 18px;background:#fff;padding:0 0 30px;border-radius:3px;
box-shadow:0 2px 16px rgba(0,0,0,.08)}
.band{background:var(--navy);color:#fff;padding:12px 44px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;
font-size:11px;letter-spacing:.08em;text-transform:uppercase}.band b{font-weight:700}
.body{padding:8px 44px 0}
h1{font-size:26px;margin:20px 0 4px;letter-spacing:-.01em}
.meta{color:var(--muted);margin:0 0 4px;font-size:13px}.meta span+span:before{content:" · "}
h2{font-size:17px;margin:30px 0 10px;padding-bottom:5px;border-bottom:2px solid var(--navy);letter-spacing:-.005em}
h3{font-size:13.5px;margin:18px 0 6px;color:var(--navy)}
.warn{background:#fff4e0;border-left:4px solid #eda100;padding:8px 12px;margin:12px 0}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:16px 0 4px}
.kpi{border:1px solid var(--line);border-top:4px solid var(--c,var(--navy));border-radius:4px;padding:10px 12px;background:#fff}
.kpi .l{font-size:10.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
.kpi .v{font-size:20px;font-weight:700;margin:3px 0 1px;line-height:1.2}.kpi .s{font-size:11.5px;color:var(--muted)}
.key{background:var(--soft);border-radius:4px;padding:12px 18px 12px 16px;margin:14px 0}
.key ol{margin:6px 0 0;padding-left:20px}.key li{margin:4px 0}
.two{display:grid;grid-template-columns:1.35fr 1fr;gap:16px;align-items:start}
.box{border:1px solid var(--line);border-radius:4px;padding:10px 14px}
.exp{display:inline-block;font-size:10.5px;font-weight:700;text-transform:uppercase;background:#fff1cc;padding:2px 8px;
border-radius:99px;margin-left:6px;vertical-align:middle}
table{border-collapse:collapse;width:100%;margin:6px 0 4px;font-size:12.5px}
th,td{border-bottom:1px solid var(--line);padding:5px 7px;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:600;background:var(--soft);font-size:11.5px}
td.n,th.n{text-align:right;white-space:nowrap}tr.total td{font-weight:700;border-top:1.5px solid var(--ink)}
.cap{font-size:11.5px;color:var(--muted);margin:2px 0 10px}.fig{margin:8px 0 2px}
.small{font-size:11.5px;color:var(--muted)}ul.tight{margin:4px 0;padding-left:18px}ul.tight li{margin:3px 0}
.dec td{height:30px}.sign{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:12px}
.sign div{border:1px solid var(--line);border-radius:4px;padding:8px 10px;min-height:78px;font-size:12px;color:var(--muted)}
.sign b{display:block;color:var(--ink);margin-bottom:22px}
dl{margin:4px 0;font-size:12.5px}dt{font-weight:600;margin-top:6px}dd{margin:0 0 0 0;color:#3a3936}
.foot{max-width:880px;margin:0 auto;color:var(--muted);font-size:11.5px;text-align:center}
@media print{html{background:#fff}body{padding:0}.sheet{box-shadow:none;max-width:none;margin:0}h2{break-after:avoid}
.fig,table,.kpis,.key{break-inside:avoid}}
@media (max-width:720px){.kpis{grid-template-columns:1fr 1fr}.two,.sign{grid-template-columns:1fr}.body{padding:8px 16px 0}
.band{padding:10px 16px}}"""

TONES = {
    "expansion": "#1baf7a",
    "overheating": "#eda100",
    "slowdown": "#2a78d6",
    "stress": "#4a3aa7",
    "alarm": "#d6453d",
    "calm": "#1baf7a",
}


def _table(headers, rows, numeric=(), cls="", total=False) -> str:
    e = html.escape
    head = "".join(f'<th class="n">{e(h)}</th>' if i in numeric else f"<th>{e(h)}</th>" for i, h in enumerate(headers))
    body = []
    for k, r in enumerate(rows):
        tr = ' class="total"' if total and k == len(rows) - 1 else ""
        body.append(
            f"<tr{tr}>"
            + "".join(f'<td class="n">{e(str(c))}</td>' if i in numeric else f"<td>{e(str(c))}</td>" for i, c in enumerate(r))
            + "</tr>"
        )
    c = f' class="{cls}"' if cls else ""
    return f"<table{c}><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def _scenario_headers(pack: dict) -> tuple[list[str], tuple]:
    lang = pack["lang"]
    headers = [t(f"scen.col.{c}", lang) for c in ("scenario", "period", "regime", "relevance", "impact")]
    if pack["aum"]:
        headers.append(t("scen.col.impact_eur", lang))
    return headers, (3, 4, 5)


def to_pack_html(pack: dict) -> str:
    lang, note = pack["lang"], pack["note"]
    e = html.escape
    x = text(pack)
    fig = figures(pack)

    def figure(key, caption):
        return f'<div class="fig">{fig[key]}</div><p class="cap">{e(caption)}</p>' if fig.get(key) else ""

    exp_tag = f'<span class="exp">{e(t("experimental", lang))}</span>' if pack["experimental"] else ""
    kpis = "".join(
        f'<div class="kpi" style="--c:{TONES.get(k["tone"], "#0b1f3a")}"><div class="l">{e(k["label"])}</div>'
        f'<div class="v">{e(k["value"])}{exp_tag if i == 0 else ""}</div><div class="s">{e(k["sub"])}</div></div>'
        for i, k in enumerate(x["kpis"])
    )
    parts = [
        '<section class="sheet">',
        f'<div class="band"><b>Vigie · {e(t("cn.kicker", lang))}</b><span>{e(x["classification"])}</span>'
        f"<span>{e(x['ref'])}</span></div>",
        '<div class="body">',
        f"<h1>{e(x['title'])}</h1>",
        '<p class="meta">' + "".join(f"<span>{e(m)}</span>" for m in x["meta"]) + "</p>",
    ]
    if note["synthetic"]:
        parts.append(f"<p class='warn'>{e(note['synthetic'])}</p>")
    parts += [
        f"<h2>{e(t('cn.s.summary', lang))}</h2>",
        f'<div class="kpis">{kpis}</div>',
        f'<div class="key"><b>{e(t("cn.key", lang))}</b><ol>' + "".join(f"<li>{e(k)}</li>" for k in x["key"]) + "</ol></div>",
        f'<div class="box"><b>{e(t("bul.committee", lang))}</b><ul class="tight">'
        + "".join(f"<li>{e(p)}</li>" for p in pack["points"])
        + f'</ul><p class="small">{e(t("bul.not_advice", lang))}</p></div>',
    ]
    if pack["experimental"]:
        parts.append(f"<p class='small'>{e(pack['experimental'])}</p>")

    # 1. regime
    parts += [
        f"<h2>{e(t('cn.s.regime', lang))}</h2>",
        f"<p>{e(x['regime_text'])}</p><p class='small'>{e(note['regime_desc'])}</p>",
        f"<h3>{e(t('cn.chart.probs', lang))}</h3>",
        figure("probs", t("cn.chart.probs_help", lang, model=t(f"model.{pack['model']}", lang))),
        f"<h3>{e(t('cn.chart.equity', lang))}</h3>",
        figure("equity", t("cn.chart.equity_help", lang)),
        f"<h3>{e(t('cn.chart.dims', lang))}</h3>",
        figure("dims", t("cn.chart.dims_help", lang)),
        _table(
            [t(f"cn.col.{c}", lang) for c in ("dimension", "score", "week", "month", "threshold", "gap", "status")],
            x["dims"],
            (1, 2, 3, 4, 5),
        ),
        f"<h3>{e(t('cn.outlook', lang))}</h3>",
        '<ul class="tight">' + "".join(f"<li>{e(s)}</li>" for s in x["outlook"]) + "</ul>",
        f"<p class='cap'>{e(x['outlook_caveat'])}</p>",
    ]
    # 2. drivers
    parts += [
        f"<h2>{e(t('cn.s.drivers', lang))}</h2>",
        f"<h3>{e(t('cn.chart.contrib', lang))}</h3>",
        figure("contrib", t("cn.chart.contrib_help", lang)),
        '<ul class="tight">' + "".join(f"<li>{e(w)}</li>" for w in x["why"]) + "</ul>",
        f"<h3>{e(t('cn.monitor', lang))}</h3>",
        _table(
            [t(f"cn.mon.col.{c}", lang) for c in ("indicator", "dimension", "level", "week", "month", "z", "pct")],
            x["monitor"],
            (2, 3, 4, 5, 6),
        ),
        f"<p class='cap'>{e(t('cn.monitor_help', lang, date=fmt_date(pack['date'], lang)))}</p>",
    ]
    # 3. alarm
    parts += [
        f"<h2>{e(t('cn.s.alarm', lang))}</h2>",
        figure(
            "alarm",
            t("cn.chart.alarm_help", lang, threshold=fmt_pct(pack["alarm"]["threshold"], lang), n=pack["alarm"]["confirm_days"]),
        ),
        '<div class="two"><div>',
        '<ul class="tight">' + "".join(f"<li>{e(s)}</li>" for s in x["alarm_lines"]) + "</ul>",
        "</div><div>",
        _table([t("cn.alarm.item", lang), t("cn.alarm.value", lang)], x["alarm_rows"], (1,)),
        "</div></div>",
    ]
    # 4. stress tests
    headers, numeric = _scenario_headers(pack)
    names = pack["scenario_names"]
    parts += [
        f"<h2>{e(t('cn.s.stress', lang, fund=pack['fund_name']))}</h2>",
        f"<p class='small'>{e(x['allocation'])}</p>",
        f"<h3>{e(t('cn.chart.library', lang))}</h3>",
        figure("library", t("cn.chart.library_help", lang)),
        f"<h3>{e(t('cn.selected', lang))}</h3>",
        _table(headers, x["scen_rows"], numeric),
        '<ul class="tight">'
        + "".join(f"<li><b>{e(s['name'])}</b>{e(_sep(lang))}{e(s['why'])}</li>" for s in note["scenarios"])
        + "</ul>",
        f"<h3>{e(t('pack.crash.by_asset', lang))}</h3>",
        _table(
            [t("scen.by_asset", lang), t("pack.weight", lang)] + names,
            x["contrib_rows"],
            tuple(range(1, 2 + len(names))),
            total=True,
        ),
        f"<p class='cap'>{e(t('pack.crash.help', lang))} {e(t('scen.indicative', lang))}</p>",
    ]
    # 5. reliability
    parts += [
        f"<h2>{e(t('cn.s.trust', lang))}</h2>",
        '<ul class="tight">' + "".join(f"<li>{e(s)}</li>" for s in x["trust"]) + "</ul>",
    ]
    if fig.get("live"):
        parts += [f"<h3>{e(t('cn.chart.live', lang))}</h3>", figure("live", t("pack.chart.help", lang))]
    parts += [
        '<div class="two"><div>',
        f"<h3>{e(t('cn.bt.title', lang))}</h3>",
        _table([t("cn.bt.metric", lang), t("cn.bt.published", lang), t("cn.bt.recomputed", lang)], x["backtest"], (1, 2)),
        f"<p class='cap'>{e(t('cn.bt.help', lang))}</p>",
        "</div><div>",
    ]
    if fig.get("reliability"):
        parts += [f"<h3>{e(t('cn.chart.reliability', lang))}</h3>", figure("reliability", t("cn.chart.rel_help", lang))]
    parts.append("</div></div>")
    # 6. other zones
    parts.append(f"<h2>{e(t('cn.s.world', lang))}</h2>")
    if x["regions"]:
        parts += [
            _table([t(f"cn.region.col.{c}", lang) for c in ("zone", "date", "regime", "alarm")], x["regions"]),
            f"<p class='cap'>{e(t('board.note', lang))}</p>",
        ]
    else:
        parts.append(f"<p class='small'>{e(t('cn.region.none', lang))}</p>")
    # 7. decisions
    parts += [
        f"<h2>{e(t('cn.s.decisions', lang))}</h2>",
        f"<p class='small'>{e(t('pack.decisions.help', lang))}</p>",
        '<table class="dec"><thead><tr>'
        + "".join(f"<th>{e(t(f'cn.dec.{k}', lang))}</th>" for k in ("item", "decision", "owner", "due"))
        + "</tr></thead><tbody>"
        + "<tr><td></td><td></td><td></td><td></td></tr>" * 5
        + "</tbody></table>",
        '<div class="sign">'
        + "".join(
            f"<div><b>{e(t(f'cn.sign.{k}', lang))}</b>{e(t('cn.sign.fields', lang))}</div>"
            for k in ("prepared", "reviewed", "approved")
        )
        + "</div>",
    ]
    # 8. method
    parts += [
        f"<h2>{e(t('cn.s.method', lang))}</h2>",
        f"<p>{e(note['method'])}</p><p>{e(note['limits'])}</p>",
        f"<h3>{e(t('cn.regimes', lang))}</h3>",
        "<dl>" + "".join(f"<dt>{e(a)}</dt><dd>{e(b)}</dd>" for a, b in x["regime_defs"]) + "</dl>",
        f"<h3>{e(t('cn.glossary', lang))}</h3>",
        "<dl>" + "".join(f"<dt>{e(a)}</dt><dd>{e(b)}</dd>" for a, b in x["glossary"]) + "</dl>",
        f"<p class='small'>{e(note['disclaimer'])} {e(note['ai'])}</p><p class='small'>{e(note['sources'])}</p>",
        "</div></section>",
    ]
    content = "".join(parts)
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return (
        f"<!doctype html><html lang='{lang}'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{e(x['title'])} · {e(fmt_date(pack['date'], lang))}</title><style>{CSS}</style></head><body>{content}"
        f"<p class='foot'>{e(t('pack.footer', lang, sha=digest[:16]))}</p></body></html>"
    )


# ---------------------------------------------------------------- Markdown
def to_pack_markdown(pack: dict) -> str:
    """The note as text (no charts): for an e-mail or the committee minutes."""
    lang, note = pack["lang"], pack["note"]
    x = text(pack)

    def table(headers, rows, numeric=()):
        out = [
            "| " + " | ".join(headers) + " |",
            "|" + "|".join("---:" if i in numeric else "---" for i in range(len(headers))) + "|",
        ]
        out += ["| " + " | ".join(str(c).replace("|", "/") for c in r) + " |" for r in rows]
        return out

    lines = [f"# {x['title']}", "", " · ".join(x["meta"]), "", f"_{x['classification']} · {x['ref']}_", ""]
    if note["synthetic"]:
        lines += [f"> {note['synthetic']}", ""]
    lines += [f"## {t('cn.s.summary', lang)}", ""]
    lines += [f"- **{k['label']}**{_sep(lang)}{k['value']} ({k['sub']})" for k in x["kpis"]]
    lines += ["", f"**{t('cn.key', lang)}**", ""] + [f"{i}. {k}" for i, k in enumerate(x["key"], start=1)]
    lines += ["", f"**{t('bul.committee', lang)}**", ""] + [f"- {p}" for p in pack["points"]]
    lines += ["", f"_{t('bul.not_advice', lang)}_", ""]
    lines += [f"## {t('cn.s.regime', lang)}", "", x["regime_text"], "", f"_{note['regime_desc']}_", ""]
    lines += table(
        [t(f"cn.col.{c}", lang) for c in ("dimension", "score", "week", "month", "threshold", "gap", "status")],
        x["dims"],
        (1, 2, 3, 4, 5),
    )
    lines += ["", f"**{t('cn.outlook', lang)}**", ""] + [f"- {s}" for s in x["outlook"]] + ["", f"_{x['outlook_caveat']}_", ""]
    lines += [f"## {t('cn.s.drivers', lang)}", ""] + [f"- {w}" for w in x["why"]] + ["", f"**{t('cn.monitor', lang)}**", ""]
    lines += table(
        [t(f"cn.mon.col.{c}", lang) for c in ("indicator", "dimension", "level", "week", "month", "z", "pct")],
        x["monitor"],
        (2, 3, 4, 5, 6),
    )
    lines += ["", f"_{t('cn.monitor_help', lang, date=fmt_date(pack['date'], lang))}_", ""]
    lines += [f"## {t('cn.s.alarm', lang)}", ""] + table(
        [t("cn.alarm.item", lang), t("cn.alarm.value", lang)], x["alarm_rows"], (1,)
    )
    lines += [""] + [f"- {s}" for s in x["alarm_lines"]] + [""]
    headers, numeric = _scenario_headers(pack)
    lines += [f"## {t('cn.s.stress', lang, fund=pack['fund_name'])}", "", x["allocation"], ""]
    lines += [f"**{t('cn.chart.library', lang)}**", ""]
    lines += table(
        [t("scen.col.scenario", lang), t("scen.col.period", lang), t("scen.col.impact", lang)]
        + ([t("scen.col.impact_eur", lang)] if pack["aum"] else []),
        [
            [("**" + r["name"] + "**") if r["selected"] else r["name"], r["period"], _loss(r["total"], pack)]
            + ([_money(r["total"], pack)] if pack["aum"] else [])
            for r in pack["library"]
        ],
        (2, 3),
    )
    lines += ["", f"**{t('cn.selected', lang)}**", ""] + table(headers, x["scen_rows"], numeric) + [""]
    lines += table(
        [t("scen.by_asset", lang), t("pack.weight", lang)] + pack["scenario_names"],
        x["contrib_rows"],
        tuple(range(1, 2 + len(pack["totals"]))),
    )
    lines += ["", f"_{t('pack.crash.help', lang)} {t('scen.indicative', lang)}_", ""]
    lines += [f"## {t('cn.s.trust', lang)}", ""] + [f"- {s}" for s in x["trust"]] + [""]
    lines += table([t("cn.bt.metric", lang), t("cn.bt.published", lang), t("cn.bt.recomputed", lang)], x["backtest"], (1, 2)) + [
        ""
    ]
    lines += [f"## {t('cn.s.world', lang)}", ""]
    lines += (
        table([t(f"cn.region.col.{c}", lang) for c in ("zone", "date", "regime", "alarm")], x["regions"])
        if x["regions"]
        else [t("cn.region.none", lang)]
    )
    lines += ["", f"## {t('cn.s.decisions', lang)}", "", t("pack.decisions.help", lang), ""]
    lines += table([t(f"cn.dec.{k}", lang) for k in ("item", "decision", "owner", "due")], [["", "", "", ""]] * 3)
    lines += [""] + [f"- {t(f'cn.sign.{k}', lang)}{_sep(lang)}" for k in ("prepared", "reviewed", "approved")]
    lines += ["", f"## {t('cn.s.method', lang)}", "", note["method"], "", note["limits"], ""]
    lines += [f"- **{a}**{_sep(lang)}{b}" for a, b in x["glossary"]]
    lines += ["", note["disclaimer"], "", note["ai"], "", note["sources"], ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- PDF
NAVY = (11, 31, 58)
INK = (29, 29, 27)
GREY = (107, 106, 102)
LINE = (227, 226, 221)
SOFT = (246, 245, 241)


def _md(text: str) -> str:
    """Text for fpdf2's markdown mode: its markers doubled (**, __, --, ~~) are broken by a zero-width-free space."""
    for mark in ("**", "__", "--", "~~"):
        text = text.replace(mark, mark[0] + " " + mark[1])
    return text


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def to_pack_pdf(pack: dict) -> bytes:
    """The same note as an A4 PDF: Inter typeface, the SVG charts drawn natively, page numbers and fingerprint."""
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    lang, note = pack["lang"], pack["note"]
    x = text(pack)
    fig = figures(pack)
    footer_hash = hashlib.sha256(to_pack_html(pack).encode("utf-8")).hexdigest()[:16]
    date_text = fmt_date(pack["date"], lang)

    class Note(FPDF):
        def header(self):
            self.set_fill_color(*NAVY)
            self.rect(0, 0, self.w, 9, style="F")
            self.set_xy(15, 2.6)
            self.set_text_color(255, 255, 255)
            self.set_font("Inter", "B", 7.5)
            self.cell(60, 4, f"VIGIE · {t('cn.kicker', lang).upper()}")
            self.set_font("Inter", "", 7)
            self.cell(self.w - 30 - 60, 4, f"{x['classification']}  ·  {x['ref']}", align="R")
            self.set_text_color(*INK)
            self.set_fill_color(255, 255, 255)
            self.set_y(15)

        def footer(self):
            self.set_y(-11)
            self.set_draw_color(*LINE)
            self.line(15, self.get_y() - 1, self.w - 15, self.get_y() - 1)
            self.set_font("Inter", "", 7)
            self.set_text_color(*GREY)
            self.cell(0, 5, f"{x['title']} · {date_text} · {t('pack.footer', lang, sha=footer_hash)}")
            self.set_x(15)
            self.cell(0, 5, f"{self.page_no()} / {{nb}}", align="R")
            self.set_text_color(*INK)

    pdf = Note(format="A4")
    pdf.add_font("Inter", "", str(FONTS / "Inter-Regular.otf"))
    pdf.add_font("Inter", "B", str(FONTS / "Inter-SemiBold.otf"))
    pdf.add_font("Inter", "I", str(FONTS / "Inter-Italic.otf"))
    pdf.add_font("InterBold", "", str(FONTS / "Inter-Bold.otf"))
    pdf.set_title(f"{x['title']} · {date_text}")
    pdf.set_author("Vigie")
    pdf.alias_nb_pages()
    pdf.set_creation_date(pd.Timestamp(2026, 1, 1, tz="UTC").to_pydatetime())  # fixed: same inputs, same bytes
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(True, margin=16)
    pdf.add_page()
    W = pdf.w - pdf.l_margin - pdf.r_margin
    bottom = pdf.h - 16

    def room(mm: float):
        if pdf.get_y() + mm > bottom:
            pdf.add_page()

    def nb(s: str) -> str:
        """Keep a number with its unit on one line: '3 %', '8,4 M€', '12 pb'."""
        for unit in (" %", " M€", " k€", " pts", " pt", " pb", " j ", " »", " :"):
            s = s.replace(unit, "\u00a0" + unit[1:])
        return s.replace("« ", "«\u00a0")

    def para(s, size=9.2, style="", color=INK, gap=1.4, w=None, lh=1.42):
        pdf.set_text_color(*color)
        pdf.set_font("Inter", style, size)
        pdf.multi_cell(w or W, size * 0.3528 * lh, nb(s), new_x="LMARGIN", new_y="NEXT", align="L")
        pdf.ln(gap)
        pdf.set_text_color(*INK)

    def caption(s):
        para(s, 7.6, color=GREY, gap=2.2)

    def h2(s, need=30):
        room(need)
        pdf.ln(3.5)
        pdf.set_font("InterBold", "", 12.5)
        pdf.set_text_color(*NAVY)
        pdf.cell(W, 6.5, s, new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(*NAVY)
        pdf.set_line_width(0.5)
        pdf.line(pdf.l_margin, pdf.get_y() + 0.6, pdf.l_margin + W, pdf.get_y() + 0.6)
        pdf.set_line_width(0.2)
        pdf.ln(3.2)
        pdf.set_text_color(*INK)

    def h3(s, need=20):
        room(need)
        pdf.ln(1.2)
        pdf.set_font("Inter", "B", 9.6)
        pdf.set_text_color(*NAVY)
        pdf.cell(W, 5, s, new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(*INK)
        pdf.ln(0.6)

    def bullets(items, size=9.0, w=None, x0=None, markdown=False):
        for item in items:
            pdf.set_font("Inter", "", size)
            n_lines = len(
                pdf.multi_cell((w or W) - 3.5, size * 0.3528 * 1.42, nb(item), dry_run=True, output="LINES", markdown=markdown)
            )
            room(n_lines * size * 0.3528 * 1.42 + 1)
            left = x0 if x0 is not None else pdf.l_margin
            pdf.set_x(left)
            pdf.set_text_color(*GREY)
            pdf.cell(3.5, size * 0.3528 * 1.42, "•")
            pdf.set_text_color(*INK)
            pdf.multi_cell(
                (w or W) - 3.5, size * 0.3528 * 1.42, nb(item), new_x="LMARGIN", new_y="NEXT", align="L", markdown=markdown
            )
            pdf.ln(0.9)

    def svg(key, width=None, x0=None):
        if not fig.get(key):
            return 0.0
        width = width or W
        sw, sh = charts.size(fig[key])
        height = width * sh / sw
        room(height + 8)
        y = pdf.get_y()
        pdf.image(io.BytesIO(charts.for_pdf(fig[key])), x=x0 if x0 is not None else pdf.l_margin, y=y, w=width)
        pdf.set_y(y + height + 1)
        return height

    def table(headers, rows, widths, numeric=(), bold_last=False, size=8.0, row_height=None, x0=None, width=None):
        need = 9 + len(rows) * (row_height or 6.0)
        if pdf.get_y() + need > bottom and need < bottom - 30:
            pdf.add_page()
        pdf.set_font("Inter", "", size)
        pdf.set_draw_color(*LINE)
        pdf.set_fill_color(255, 255, 255)
        align = tuple("RIGHT" if i in numeric else "LEFT" for i in range(len(headers)))
        head = FontFace(emphasis="BOLD", color=GREY, fill_color=SOFT, size_pt=size - 0.4)
        margin = pdf.l_margin
        if x0 is not None:  # fpdf2 tables start at the left margin: move it for a table in the right column
            pdf.set_left_margin(x0)
            pdf.set_x(x0)
        with pdf.table(
            col_widths=widths,
            text_align=align,
            borders_layout="HORIZONTAL_LINES",
            headings_style=head,
            line_height=size * 0.3528 * 1.35,
            padding=(1.1, 1.4, 1.1, 1.4),
            width=width or W,
            align="LEFT",
            min_row_height=row_height,
        ) as tbl:
            tbl.row(list(headers))
            for i, r in enumerate(rows):
                style = FontFace(emphasis="BOLD") if bold_last and i == len(rows) - 1 else None
                tbl.row([str(c) for c in r], style=style)
        pdf.set_left_margin(margin)
        pdf.ln(1.6)

    # ---- title block
    pdf.set_font("InterBold", "", 20)
    pdf.cell(W, 9, x["title"], new_x="LMARGIN", new_y="NEXT")
    para(" · ".join(x["meta"]), 8.6, color=GREY, gap=1.5)
    if note["synthetic"]:
        pdf.set_fill_color(255, 244, 224)
        pdf.set_draw_color(237, 161, 0)
        y = pdf.get_y()
        pdf.rect(pdf.l_margin, y, W, 7, style="F")
        pdf.set_fill_color(237, 161, 0)
        pdf.rect(pdf.l_margin, y, 1.2, 7, style="F")
        pdf.set_xy(pdf.l_margin + 3.5, y + 1.3)
        pdf.set_font("Inter", "B", 8.4)
        pdf.set_text_color(122, 78, 0)
        pdf.cell(W - 4, 4.4, note["synthetic"])
        pdf.set_text_color(*INK)
        pdf.set_y(y + 9)

    # ---- executive summary
    h2(t("cn.s.summary", lang))
    n = len(x["kpis"])
    gap = 3.0
    kw = (W - gap * (n - 1)) / n
    ky = pdf.get_y()
    kh = 24.0
    for i, k in enumerate(x["kpis"]):
        kx = pdf.l_margin + i * (kw + gap)
        pdf.set_draw_color(*LINE)
        pdf.set_fill_color(255, 255, 255)
        pdf.rect(kx, ky, kw, kh, style="D")
        pdf.set_fill_color(*_rgb(TONES.get(k["tone"], "#0b1f3a")))
        pdf.rect(kx, ky, kw, 1.3, style="F")
        pdf.set_xy(kx + 3, ky + 3.4)
        pdf.set_font("Inter", "B", 6.6)
        pdf.set_text_color(*GREY)
        pdf.cell(kw - 6, 3.4, k["label"].upper())
        pdf.set_xy(kx + 3, ky + 7.6)
        value = k["value"]
        size = 13.5 if pdf.get_string_width(value) < kw * 3 else 11
        pdf.set_font("InterBold", "", size)
        while pdf.get_string_width(value) > kw - 6 and size > 7:
            size -= 0.5
            pdf.set_font("InterBold", "", size)
        pdf.set_text_color(*INK)
        pdf.cell(kw - 6, 6, value)
        pdf.set_xy(kx + 3, ky + 14.6)
        pdf.set_font("Inter", "", 7.1)
        pdf.set_text_color(*GREY)
        sub = (t("experimental", lang).capitalize() + " · " if i == 0 and pack["experimental"] else "") + k["sub"]
        pdf.multi_cell(kw - 6, 3.2, nb(sub), align="L")
    pdf.set_text_color(*INK)
    pdf.set_y(ky + kh + 4)

    # key messages on a tinted panel
    pdf.set_font("Inter", "", 8.9)
    lh = 8.9 * 0.3528 * 1.42
    inner = W - 14
    heights = []
    for k in x["key"]:
        lines_n = len(pdf.multi_cell(inner - 1, lh, nb(k), dry_run=True, output="LINES", align="L"))
        heights.append(lines_n * lh + 1.1)
    box_h = 9 + sum(heights) + 2
    room(box_h + 2)
    y = pdf.get_y()
    pdf.set_fill_color(*SOFT)
    pdf.rect(pdf.l_margin, y, W, box_h, style="F")
    pdf.set_fill_color(*NAVY)
    pdf.rect(pdf.l_margin, y, 1.2, box_h, style="F")
    pdf.set_xy(pdf.l_margin + 5, y + 3)
    pdf.set_font("Inter", "B", 9.6)
    pdf.set_text_color(*NAVY)
    pdf.cell(W - 10, 4.5, t("cn.key", lang), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*INK)
    pdf.set_y(y + 9)
    for i, k in enumerate(x["key"], start=1):
        pdf.set_x(pdf.l_margin + 5)
        pdf.set_font("Inter", "B", 8.9)
        pdf.cell(5, lh, f"{i}.")
        pdf.set_font("Inter", "", 8.9)
        pdf.multi_cell(inner - 1, lh, nb(k), new_x="LMARGIN", new_y="NEXT", align="L")
        pdf.ln(1.1)
    pdf.set_y(y + box_h + 3)
    h3(t("bul.committee", lang), 24)
    bullets(pack["points"], 8.9)
    caption(t("bul.not_advice", lang))
    if pack["experimental"]:
        caption(pack["experimental"])
    left_mm = bottom - pdf.get_y() - 22  # heading and caption
    sw_, sh_ = charts.size(fig["alarm"]) if fig.get("alarm") else (760, 220)
    width = min(W, max(left_mm, 0) * sw_ / sh_)
    if width < W * 0.6:  # too little room even for a smaller chart: it opens the next page at full size
        width = W
    h3(t("cn.chart.alarm", lang), 12)
    svg("alarm", width=width, x0=pdf.l_margin + (W - width) / 2)  # a smaller chart is centred
    caption(t("cn.chart.alarm_help", lang, threshold=fmt_pct(pack["alarm"]["threshold"], lang), n=pack["alarm"]["confirm_days"]))

    # ---- 1. regime
    pdf.add_page()
    h2(t("cn.s.regime", lang))
    para(x["regime_text"], 9.0)
    para(note["regime_desc"], 8.2, color=GREY)
    h3(t("cn.chart.probs", lang), 70)
    svg("probs")
    caption(t("cn.chart.probs_help", lang, model=t(f"model.{pack['model']}", lang)))
    h3(t("cn.chart.equity", lang), 64)
    svg("equity")
    caption(t("cn.chart.equity_help", lang))
    h3(t("cn.chart.dims", lang), 60)
    svg("dims")
    caption(t("cn.chart.dims_help", lang))
    table(
        [t(f"cn.col.{c}", lang) for c in ("dimension", "score", "week", "month", "threshold", "gap", "status")],
        x["dims"],
        (24, 14, 14, 14, 12, 15, 17),
        numeric=(1, 2, 3, 4, 5),
    )
    h3(t("cn.outlook", lang), 30)
    bullets(x["outlook"], 8.6)
    caption(x["outlook_caveat"])

    # ---- 2. drivers
    h2(t("cn.s.drivers", lang), need=100)
    h3(t("cn.chart.contrib", lang), 90)
    svg("contrib")
    caption(t("cn.chart.contrib_help", lang))
    bullets(x["why"], 8.6)
    h3(t("cn.monitor", lang), 70)
    table(
        [t(f"cn.mon.col.{c}", lang) for c in ("indicator", "dimension", "level", "week", "month", "z", "pct")],
        x["monitor"],
        (44, 16, 14, 14, 14, 11, 12),
        numeric=(2, 3, 4, 5, 6),
        size=7.6,
    )
    caption(t("cn.monitor_help", lang, date=fmt_date(pack["date"], lang)))

    # ---- 3. alarm
    h2(t("cn.s.alarm", lang), need=70)
    col = W * 0.56
    y = pdf.get_y()
    bullets(x["alarm_lines"], 8.5, w=col - 4)
    y_left = pdf.get_y()
    pdf.set_y(y)
    table(
        [t("cn.alarm.item", lang), t("cn.alarm.value", lang)],
        x["alarm_rows"],
        (60, 40),
        numeric=(1,),
        size=7.8,
        x0=pdf.l_margin + col,
        width=W - col,
    )
    pdf.set_y(max(y_left, pdf.get_y()) + 1)

    # ---- 4. stress tests
    h2(t("cn.s.stress", lang, fund=pack["fund_name"]), need=110)
    para(x["allocation"], 8.4, color=GREY)
    h3(t("cn.chart.library", lang), 80)
    svg("library")
    caption(t("cn.chart.library_help", lang))
    h3(t("cn.selected", lang), 40)
    headers, numeric = _scenario_headers(pack)
    widths = [44, 30, 22, 14, 14] + ([14] if pack["aum"] else [])
    table(headers, x["scen_rows"], widths, numeric=numeric)
    # Bold scenario names (fpdf2 markdown): the names come from config/scenarios.yaml, '*' and '_' kept literal.
    bullets([f"**{_md(s['name'])}**{_sep(lang)}{_md(s['why'])}" for s in note["scenarios"]], 8.4, markdown=True)
    names = pack["scenario_names"]
    h3(t("pack.crash.by_asset", lang), 20 + 6 * (len(pack["contrib"]) + 2))
    table(
        [t("scen.by_asset", lang), t("pack.weight", lang)] + names,
        x["contrib_rows"],
        [30, 10] + [60 / max(len(names), 1)] * len(names),
        numeric=tuple(range(1, 2 + len(names))),
        bold_last=True,
        size=7.6,
    )
    caption(f"{t('pack.crash.help', lang)} {t('scen.indicative', lang)}")

    # ---- 5. reliability
    h2(t("cn.s.trust", lang), need=60)
    bullets(x["trust"], 8.6)
    if fig.get("live"):
        h3(t("cn.chart.live", lang), 60)
        svg("live")
        caption(t("pack.chart.help", lang))
    room(75)
    y = pdf.get_y()
    left = W * 0.56
    h3(t("cn.bt.title", lang), 60)
    table(
        [t("cn.bt.metric", lang), t("cn.bt.published", lang), t("cn.bt.recomputed", lang)],
        x["backtest"],
        (46, 27, 27),
        numeric=(1, 2),
        size=7.8,
        width=left - 4,
    )
    para(t("cn.bt.help", lang), 7.4, color=GREY, w=left - 4)
    y_left = pdf.get_y()
    if fig.get("reliability"):
        pdf.set_xy(pdf.l_margin + left, y)
        pdf.set_font("Inter", "B", 9.6)
        pdf.set_text_color(*NAVY)
        pdf.cell(W - left, 6.2, t("cn.chart.reliability", lang))
        pdf.set_text_color(*INK)
        sw, sh = charts.size(fig["reliability"])
        rw = W - left
        pdf.image(io.BytesIO(charts.for_pdf(fig["reliability"])), x=pdf.l_margin + left, y=y + 7, w=rw)
        pdf.set_xy(pdf.l_margin + left, y + 7 + rw * sh / sw + 1)
        pdf.set_font("Inter", "", 7.4)
        pdf.set_text_color(*GREY)
        pdf.multi_cell(rw, 7.4 * 0.3528 * 1.42, t("cn.chart.rel_help", lang), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(*INK)
        y_left = max(y_left, pdf.get_y())
    pdf.set_y(y_left + 2)

    # ---- 6. other zones
    h2(t("cn.s.world", lang))
    if x["regions"]:
        table([t(f"cn.region.col.{c}", lang) for c in ("zone", "date", "regime", "alarm")], x["regions"], (30, 18, 32, 30))
        caption(t("board.note", lang))
    else:
        caption(t("cn.region.none", lang))

    # ---- 7. decisions
    room(110)
    h2(t("cn.s.decisions", lang))
    caption(t("pack.decisions.help", lang))
    table(
        [t(f"cn.dec.{k}", lang) for k in ("item", "decision", "owner", "due")],
        [["", "", "", ""]] * 5,
        (24, 46, 16, 14),
        row_height=10,
    )
    pdf.ln(2)
    y = pdf.get_y()
    sw = (W - 8) / 3
    for i, k in enumerate(("prepared", "reviewed", "approved")):
        sx = pdf.l_margin + i * (sw + 4)
        pdf.set_draw_color(*LINE)
        pdf.rect(sx, y, sw, 30, style="D")
        pdf.set_xy(sx + 3, y + 2.5)
        pdf.set_font("Inter", "B", 8.4)
        pdf.cell(sw - 6, 4, t(f"cn.sign.{k}", lang))
        pdf.set_font("Inter", "", 7.6)
        pdf.set_text_color(*GREY)
        for j, field in enumerate(t("cn.sign.fields", lang).split(" · ")):
            pdf.set_xy(sx + 3, y + 10 + j * 6.2)
            pdf.cell(sw - 6, 4, f"{field} :" if lang == "fr" else f"{field}:")
        pdf.set_text_color(*INK)
    pdf.set_y(y + 34)

    # ---- 8. method
    h2(t("cn.s.method", lang))
    para(note["method"], 8.6)
    para(note["limits"], 8.6)
    h3(t("cn.regimes", lang), 30)
    for a, b in x["regime_defs"]:
        room(10)
        para(a, 8.4, "B", gap=0.2)
        para(b, 8.2, color=(58, 57, 54), gap=1.2)
    h3(t("cn.glossary", lang), 30)
    for a, b in x["glossary"]:
        room(10)
        para(a, 8.4, "B", gap=0.2)
        para(b, 8.2, color=(58, 57, 54), gap=1.2)
    pdf.ln(1)
    for key in ("disclaimer", "ai", "sources"):
        para(note[key], 7.6, color=GREY, gap=1.2)
    return bytes(pdf.output())
