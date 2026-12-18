"""Data of the risk committee note (`build_note`) and its short Markdown version.

The full document, with charts, is built on this data by reporting/pack.py (HTML, PDF, Markdown).
"""

import pandas as pd

from ..explain import explain, note_lines
from ..i18n import fmt_date, fmt_eur, fmt_num, fmt_pct, t
from ..scenarios import Fund, impact_table, load_funds, load_library, rank_scenarios


def build_note(
    pipeline,
    lang: str = "fr",
    model: str | None = None,
    fund: Fund | None = None,
    date=None,
    top_k: int | None = None,
    aum: float | None = None,
    explanation: dict | None = None,
) -> dict:
    """Collect everything the note shows, as plain data (easy to test and to render).

    `aum`: the fund's assets in euros; when given, each scenario impact is also shown in euros.
    `explanation`: `explain()` of the same day when the caller already has it (it re-evaluates fitted models).
    """
    settings = pipeline.settings
    state = pipeline.state(model, date)
    top_k = top_k or settings["scenarios"]["top_k"]
    assets, scenarios = load_library(settings)
    fund = fund or load_funds(settings)[1]
    ranking = rank_scenarios(scenarios, pd.Series(state.scores), pd.Series(state.probabilities)).head(top_k)
    impacts = impact_table(fund, scenarios, list(ranking["id"]))
    by_id = {s.id: s for s in scenarios}
    metrics = pipeline.evaluate(state.model)
    reg = lambda r: t(f"regime.{r}", lang)  # noqa: E731

    dims = [
        {
            "name": t(f"dimension.{d}", lang),
            "score": fmt_num(state.scores[d], lang),
            "change": fmt_num(state.scores[d] - state.previous["scores"][d], lang),
        }
        for d in ("stress", "growth", "inflation")
    ]
    drivers = sorted(state.drivers.items(), key=lambda kv: -abs(kv[1]))[:5]
    changes = []
    if state.previous["regime"] != state.regime:
        changes.append(t("dash.regime_changed", lang, old=reg(state.previous["regime"]), new=reg(state.regime)))
    else:
        changes.append(t("dash.regime_same", lang, regime=reg(state.regime)))
    for r, p in state.probabilities.items():
        old = state.previous["probabilities"][r]
        if abs(p - old) >= 0.05:
            changes.append(t("dash.prob_move", lang, regime=reg(r), old=fmt_pct(old, lang), new=fmt_pct(p, lang)))

    scen_rows = []
    for _, row in ranking.iterrows():
        sc = by_id[row["id"]]
        total = float(impacts.set_index("id").loc[row["id"], "total"])
        scen_rows.append(
            {
                "name": sc.name[lang] if lang in sc.name else sc.name["fr"],
                "period": f"{fmt_date(sc.start, lang)} – {fmt_date(sc.end, lang)}",
                "regime": reg(sc.regime),
                "relevance": fmt_pct(row["relevance"], lang),
                "impact": fmt_pct(total, lang, 1) + (f" ({fmt_eur(total * aum, lang)})" if aum else ""),
                "why": t(
                    "scen.why",
                    lang,
                    distance=fmt_num(row["distance"], lang).lstrip("+"),
                    regime=reg(sc.regime),
                    prob=fmt_pct(row["regime_probability"], lang),
                ),
            }
        )
    latency = metrics["median_latency"]
    naming = ""
    if state.states:
        agreement = [s["purity"] for s in state.states]
        naming = " " + t(
            "note.naming", lang, low=fmt_pct(min(agreement), lang), high=fmt_pct(max(agreement), lang), n=len(agreement)
        )
    calibration = ""
    fit = state.calibration.get("calibrator") or {}
    if fit.get("calibrated") and state.calibration["n_days"]:
        calibration = " " + t(
            "note.calibration",
            lang,
            days=state.calibration["n_days"],
            brier=fmt_num(state.calibration["brier"], lang, 3).lstrip("+"),
            ece=fmt_num(state.calibration["ece"], lang, 3).lstrip("+"),
        )
    return {
        "lang": lang,
        "title": t("note.title", lang),
        "as_of": t("note.as_of", lang, date=fmt_date(state.date, lang)),
        "fund": t("note.portfolio" if fund.id == "own" else "note.fund", lang, fund=fund.name.get(lang, fund.id))
        + (f" · {t('note.aum', lang, aum=fmt_eur(aum, lang))}" if aum else ""),
        "summary": t(
            "note.summary",
            lang,
            model=t(f"model.{state.model}", lang),
            regime=reg(state.regime),
            prob=fmt_pct(state.probabilities[state.regime], lang),
        ),
        # The regime's general definition, labelled as such: today's scores need not match it (the model can display a
        # regime that the rule, applied to today's scores alone, does not give; the explanation says so).
        "regime_desc": t("cn.definition", lang, regime=reg(state.regime), desc=t(f"regime.{state.regime}.desc", lang)),
        "early": t("note.early", lang, prob=fmt_pct(state.early_warning["stress"], lang)) if state.early_warning else "",
        "alarm": t(
            "note.alarm_on" if state.alarm["on"] else "note.alarm_off",
            lang,
            date=fmt_date(pd.Timestamp(state.alarm["since"]), lang) if state.alarm["on"] else "",
            score=fmt_pct(state.alarm["score"], lang),
            threshold=fmt_pct(state.alarm["threshold"], lang),
        ),
        "dimensions": dims,
        "drivers": [{"name": t(f"feature.{k}", lang), "value": fmt_num(v, lang)} for k, v in drivers],
        # 4 to 6 template sentences on what drives the reading (pfe_drai/explain.py, docs/EXPLAIN.md).
        "why": note_lines(explanation or explain(pipeline, state.model, state.date), lang),
        "changes": changes,
        "scenarios": scen_rows,
        "impact_assets": [{"name": t(f"asset.{a}", lang), "weight": fmt_pct(fund.weights.get(a, 0.0), lang)} for a in assets],
        "method": t(
            "note.method",
            lang,
            refit=settings["validation"]["refit_every_days"],
            latency=t("hist.latency_unit", lang, value=f"{latency:.0f}") if latency == latency else "n/a",
            fp=fmt_num(metrics["false_positives_per_year"], lang).lstrip("+"),
            detected=metrics["detected"],
            episodes=metrics["n_episodes"],
        )
        + naming
        + calibration,
        "limits": t("note.limits", lang),
        "disclaimer": t("note.disclaimer", lang),
        "ai": t("note.ai", lang),
        "synthetic": "" if state.is_live_data else t("note.synthetic", lang),
        "sources": t("note.sources", lang, provider=state.data_provider, model=t(f"model.{state.model}", lang)),
    }


def to_markdown(note: dict) -> str:
    lang = note["lang"]
    lines = [f"# {note['title']}", "", f"**{note['as_of']}** · {note['fund']}", ""]
    if note["synthetic"]:
        lines += [f"> ⚠ {note['synthetic']}", ""]
    lines += [f"## {t('note.s1', lang)}", "", note["summary"], "", f"**{note['alarm']}**", "", note["regime_desc"], ""]
    if note["early"]:
        lines += [note["early"], ""]
    lines += [
        f"## {t('note.s2', lang)}",
        "",
        f"| {t('note.col.dimension', lang)} | {t('note.col.score', lang)} | {t('note.col.change', lang)} |",
        "|---|---:|---:|",
    ]
    lines += [f"| {d['name']} | {d['score']} | {d['change']} |" for d in note["dimensions"]]
    lines += ["", f"{t('note.top_drivers', lang)} :" if lang == "fr" else f"{t('note.top_drivers', lang)}:", ""]
    lines += [f"- {d['name']} : {d['value']}" if lang == "fr" else f"- {d['name']}: {d['value']}" for d in note["drivers"]]
    lines += ["", f"### {t('note.why', lang)}", ""] + [f"- {line}" for line in note["why"]]
    lines += ["", f"## {t('note.s3', lang)}", ""] + [f"- {c}" for c in note["changes"]]
    lines += [
        "",
        f"## {t('note.s4', lang)}",
        "",
        "| " + " | ".join(t(f"scen.col.{c}", lang) for c in ("scenario", "period", "regime", "relevance")) + " |",
        "|---|---|---|---:|",
    ]
    lines += [f"| {s['name']} | {s['period']} | {s['regime']} | {s['relevance']} |" for s in note["scenarios"]]
    lines += [""] + [
        f"- **{s['name']}** : {s['why']}" if lang == "fr" else f"- **{s['name']}**: {s['why']}" for s in note["scenarios"]
    ]
    lines += [
        "",
        f"## {t('note.s5', lang)}",
        "",
        f"| {t('scen.col.scenario', lang)} | {t('scen.col.impact', lang)} |",
        "|---|---:|",
    ]
    lines += [f"| {s['name']} | {s['impact']} |" for s in note["scenarios"]]
    lines += ["", f"_{t('scen.indicative', lang)}_", ""]
    lines += [
        f"## {t('note.s6', lang)}",
        "",
        note["method"],
        "",
        note["limits"],
        "",
        f"## {t('note.s7', lang)}",
        "",
        note["disclaimer"],
        "",
        note["ai"],
        "",
        note["sources"],
        "",
    ]
    return "\n".join(lines)
