"""PFE DRAI dashboard: python -m pfe_drai app  (or: streamlit run app/streamlit_app.py)."""

import os
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
from plotly.subplots import make_subplots

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.learn_page import Context as LearnContext  # noqa: E402
from app.learn_page import open_card as learn_open_card  # noqa: E402
from app.learn_page import render as render_learn  # noqa: E402
from pfe_drai.config import available_regions, load_settings, resolve  # noqa: E402
from pfe_drai.data import available_providers  # noqa: E402
from pfe_drai.explain import dimension_inputs, explain, sentences  # noqa: E402
from pfe_drai.features.build import active_features  # noqa: E402
from pfe_drai.i18n import fmt_date, fmt_eur, fmt_num, fmt_pct, t  # noqa: E402
from pfe_drai.learn.cards import REGIME_CARD  # noqa: E402
from pfe_drai.models import available_models  # noqa: E402
from pfe_drai.outlook import outlook as regime_outlook  # noqa: E402
from pfe_drai.outlook import sentences as outlook_sentences  # noqa: E402
from pfe_drai.pipeline import Pipeline  # noqa: E402
from pfe_drai.publish import board as global_board  # noqa: E402
from pfe_drai.publish import history as record_history  # noqa: E402
from pfe_drai.publish import replay as storm_replay  # noqa: E402
from pfe_drai.publish.page import EXPERIMENTAL, WEATHER_ICON, page_html  # noqa: E402
from pfe_drai.publish.record import read_live  # noqa: E402
from pfe_drai.reporting import build_note, build_pack, to_html, to_markdown, to_pack_html, to_pack_pdf, to_pdf  # noqa: E402
from pfe_drai.scenarios import Fund, impact_table, load_funds, load_library, rank_scenarios  # noqa: E402
from pfe_drai.scenarios.analogues import analogue_days, measured_profiles, selection_history  # noqa: E402
from pfe_drai.scenarios.portfolio import PortfolioError, holdings_impact, parse_portfolio  # noqa: E402
from pfe_drai.scenarios.portfolio import messages as portfolio_messages  # noqa: E402
from pfe_drai.scenarios.portfolio import template as portfolio_template  # noqa: E402
from pfe_drai.theme import add_bands, band, css, get_theme, regime_colors, style_figure  # noqa: E402
from pfe_drai.validation import evaluate  # noqa: E402
from pfe_drai.validation.calibration import calibration_report  # noqa: E402
from pfe_drai.world import (  # noqa: E402
    CURRENCIES,
    HORIZONS,
    REGIONS,
    STATES,
    breadth,
    fetch_fx,
    fetch_prices,
    fx_rates,
    indicators,
    link_snapshot,
    link_to_us,
    load_markets,
    load_replay,
    local_view,
    snapshot,
)

st.set_page_config(page_title="Vigie", page_icon="⛅", layout="wide")


# ---------------------------------------------------------------- data & cache
# `python -m pfe_drai app --offline`: never download, read the last saved data (docs/FAST_START.md).
OFFLINE = os.environ.get("PFE_DRAI_OFFLINE", "").strip().lower() in ("1", "true", "yes")


@st.cache_resource(show_spinner=False)
def get_pipeline(provider: str, zone: str = "us", mode: str = "daily") -> Pipeline:
    """The data of the day: downloaded once a day and saved, so later starts open in seconds (docs/FAST_START.md)."""
    return Pipeline(load_settings(overrides={"data": {"provider": provider}}, region=zone), snapshot=mode)


def data_mode() -> str:
    if OFFLINE:
        return "offline"
    return "refresh" if st.session_state.get("refresh_data") else "daily"


@st.cache_data(show_spinner=False)
def get_probs(provider: str, model: str, zone: str = "us", mode: str = "daily") -> pd.DataFrame:
    return get_pipeline(provider, zone, mode).probabilities(model)


@st.cache_data(show_spinner=False)
def get_explanation(provider: str, model: str, zone: str, date: str, threshold: float, mode: str = "daily") -> dict:
    # `threshold` is part of the key: the sidebar slider changes the alarm the explanation reads.
    return explain(get_pipeline(provider, zone, mode), model, date)


@st.cache_data(show_spinner=False)
def get_outlook(provider: str, model: str, zone: str, date: str, mode: str = "daily") -> dict:
    return regime_outlook(get_pipeline(provider, zone, mode), model, date)


@st.cache_data(show_spinner=False, ttl=3600)
def get_world(provider: str, offline: bool = False):
    settings = load_settings()
    prices, errors = fetch_prices(settings, provider, offline)
    return prices, indicators(prices, settings), errors


@st.cache_data(show_spinner=False, ttl=3600)
def get_world_fx(provider: str, offline: bool = False):
    """Local per USD on the ETFs' trading days, the load errors, and the latest published rate."""
    settings = load_settings()
    prices = get_world(provider, offline)[0]
    fx, errors = fetch_fx(settings, provider, offline)
    rates = fx_rates(fx, load_markets(settings), prices.index, settings["world"]["fx_fill_days"])
    last = max((c.last_valid_index() for _, c in fx.items() if c.notna().any()), default=None)
    return rates, errors, last


@st.cache_data(show_spinner=False, ttl=3600)
def get_world_link(provider: str, offline: bool = False):
    prices, ind, _ = get_world(provider, offline)
    return link_to_us(prices, ind, load_settings())


@st.cache_data(show_spinner=False)
def get_track_record_page(provider: str, lang: str, files: tuple, theme: str, mode: str = "daily", full: bool = False) -> str:
    """The track-record details under the tab's history (docs/TRACK_RECORD.md), rebuilt when a file of track_record/
    changes; `full`: the whole public page, for the download.

    Built on the configured settings, not on the sidebar threshold: the record is frozen.
    """
    us_settings = load_settings(overrides={"data": {"provider": provider}})
    frozen = get_pipeline(provider, "us", mode).with_settings(us_settings)  # the US record
    return page_html(frozen, resolve(settings["publish"]["dir"]), lang, theme, app=not full)


# No Plotly toolbar over the charts: the committee reads them, it does not edit them.
CHART_CONFIG = {"displayModeBar": False}


def base_layout(fig: go.Figure, height: int = 320, **kw) -> go.Figure:
    return style_figure(fig, theme, height, **kw)


# ---------------------------------------------------------------- sidebar
settings = load_settings()
lang_label = st.sidebar.radio("Langue / Language", ["Français", "English"], horizontal=True)
lang = "fr" if lang_label == "Français" else "en"
dark = st.sidebar.toggle(t("app.dark_mode", lang), key="dark_mode")  # kept for the session
theme = get_theme(dark)
TEXT, MUTED, GRID, DIM_COLORS = theme.text, theme.muted, theme.grid, theme.dims
st.markdown(css(theme), unsafe_allow_html=True)
# Committee users see the published settings; expert mode shows the knobs and the analysis tabs.
# PFE_DRAI_PUBLIC=1 (public deployment, docs/DEPLOY.md): no expert mode and no World markets tab, whose ETF prices
# and returns are raw market data that the data licence does not allow to display publicly (derived scores are fine).
public = os.environ.get("PFE_DRAI_PUBLIC", "").strip().lower() in ("1", "true", "yes")
expert = not public and st.sidebar.toggle(t("app.expert", lang), key="expert_mode", help=t("app.expert_help", lang))

st.sidebar.header(t("app.settings", lang))
zone = st.sidebar.selectbox(t("app.region", lang), available_regions(), format_func=lambda r: t(f"region.{r}", lang))
providers = available_providers()
# `python -m pfe_drai --provider fred app` passes its choice through PFE_DRAI_PROVIDER.
default_provider = os.environ.get("PFE_DRAI_PROVIDER") or settings["data"]["provider"]
if zone == "us":
    provider = (
        st.sidebar.selectbox(t("app.data_source", lang), providers, index=providers.index(default_provider))
        if expert
        else default_provider
    )
else:
    # A region has its own data source (config/regions/<region>.yaml): the choice is not offered.
    provider = load_settings(region=zone)["data"]["provider"]
    if expert:
        st.sidebar.caption(f"{t('app.data_source', lang)}: {provider}")
    st.warning(t(f"region.experimental.{zone}", lang))
models = available_models()
model = (
    st.sidebar.selectbox(
        t("app.model", lang),
        models,
        index=models.index(settings["models"]["default"]),
        format_func=lambda m: t(f"model.{m}", lang),
    )
    if expert
    else settings["models"]["default"]
)

load_mode = data_mode()
try:
    with st.spinner(t("app.loading", lang)):
        pipeline = get_pipeline(provider, zone, load_mode)
        probs = get_probs(provider, model, zone, load_mode)
        early_probs = get_probs(provider, "gbm", zone, load_mode)
    st.session_state.pop("refresh_data", None)  # downloaded and saved: later reruns read today's copy
except Exception as exc:  # noqa: BLE001 - show the reason instead of a stack trace
    st.error(f"{type(exc).__name__}: {exc}")
    st.stop()

dates = probs.index
as_of = st.sidebar.date_input(t("app.as_of", lang), value=dates[-1].date(), min_value=dates[0].date(), max_value=dates[-1].date())
as_of = dates[dates.searchsorted(pd.Timestamp(as_of), side="right") - 1]
published_threshold = float(settings["validation"]["stress_probability_threshold"])
if expert:
    threshold = st.sidebar.slider(t("app.stress_threshold", lang), 0.2, 0.9, published_threshold, 0.05)
else:
    threshold = published_threshold
    st.sidebar.caption(t("app.defaults", lang, model=t(f"model.{model}", lang), threshold=fmt_pct(published_threshold, lang)))
pipeline.settings["validation"]["stress_probability_threshold"] = threshold
pipeline.settings["alerts"]["stress_probability"] = threshold

if pipeline.provider.is_live:
    st.sidebar.success(t("app.live_data", lang))
else:
    st.sidebar.warning(t("app.synthetic_warning", lang))
origin = pipeline.data_origin
if origin.get("fetched_at"):  # a network source: say when the data was downloaded (docs/FAST_START.md)
    stamp_at = pd.Timestamp(origin["fetched_at"])
    when = stamp_at.strftime("%d/%m/%Y %H:%M") if lang == "fr" else stamp_at.strftime("%Y-%m-%d %H:%M")
    if origin["origin"] == "fallback":
        st.sidebar.warning(t("app.data_fallback", lang, when=when))
        if expert:
            st.sidebar.caption(origin.get("error", ""))
    elif origin["origin"] == "offline":
        st.sidebar.info(t("app.data_offline", lang, when=when))
    else:
        st.sidebar.caption(t("app.data_saved" if origin["origin"] == "saved" else "app.data_downloaded", lang, when=when))
    if not OFFLINE and st.sidebar.button(t("app.data_refresh", lang), help=t("app.data_refresh_help", lang)):
        st.session_state["refresh_data"] = True
        get_pipeline.clear()
        st.cache_data.clear()
        st.rerun()
with st.sidebar.expander(t("app.methodology", lang)):
    st.write(t("method.text", lang))
st.sidebar.caption(t("disclaimer", lang))

regimes = settings["regimes"]["order"]
colors = regime_colors(settings["regimes"]["colors"], theme)
reg = lambda r: t(f"regime.{r}", lang)  # noqa: E731
state = pipeline.state(model, as_of)

# Brand bar: name, promise, the date read and whether the data are real (the sidebar says it again in full).
data_pill = (
    f'<span class="vg-pill" style="--d:#1baf7a"><span class="dot"></span>{t("app.live_data", lang)}</span>'
    if pipeline.provider.is_live
    else f'<span class="vg-pill" style="--d:#eda100"><span class="dot"></span>{t("app.simulated", lang)}</span>'
)
st.markdown(
    f"""<div class="vg-brand"><div class="left"><span class="mark" aria-hidden="true">V</span>
    <div><div class="name">{t("app.title", lang)}</div><div class="tag">{t("app.subtitle", lang)}</div></div></div>
    <div><span class="vg-pill">{t("app.as_of_pill", lang, date=fmt_date(state.date, lang))}</span>{data_pill}</div></div>""",
    unsafe_allow_html=True,
)

# The committee's path first: today's weather, then the crash tests and the note. Expert tabs only in expert mode.
TAB_KEYS = {
    "dash": "tab.dashboard",
    "scen": "tab.scenarios",
    "replay": "tab.replay",
    "board": "tab.board",
    "world": "tab.world",
    "hist": "tab.history",
    "track": "tab.track_record",
    "alerts": "tab.alerts",
    "learn_b": "tab.learn_beginner",
    "learn_p": "tab.learn_pro",
}
EXPERT_TABS = {"hist", "alerts", "learn_p"}
# One Learn level at a time: Beginner in the committee view, Pro in expert mode (it replaces Beginner).
COMMITTEE_ONLY_TABS = {"learn_b"}
shown = [
    k
    for k in TAB_KEYS
    if (k not in EXPERT_TABS if not expert else k not in COMMITTEE_ONLY_TABS) and not (public and k == "world")
]
tabs = dict(zip(shown, st.tabs([t(TAB_KEYS[k], lang) for k in shown]), strict=True))
tab_dash, tab_scen, tab_replay, tab_board, tab_track = (tabs[k] for k in ("dash", "scen", "replay", "board", "track"))

# ================================================================ DASHBOARD
with tab_dash:
    c1, c2 = st.columns([1, 1.3])
    with c1:
        p_now = state.probabilities[state.regime]
        alarm = state.alarm
        exp_badge = f'<span class="vg-exp">{t("experimental", lang)}</span>' if state.regime in EXPERIMENTAL else ""
        p_stress_line = t("bul.p_stress", lang, p=fmt_pct(state.probabilities["stress"], lang))
        if state.early_warning:
            p_stress_line += f" · {t('dash.early_short', lang, p=fmt_pct(state.early_warning['stress'], lang))}"
        signal_head = (
            t("dash.alarm_on", lang, date=fmt_date(pd.Timestamp(alarm["since"]), lang))
            if alarm["on"]
            else t("dash.alarm_off", lang)
        )
        signal_cls, signal_head = (" on", f"● {signal_head}") if alarm["on"] else ("", f"✓ {signal_head}")
        st.markdown(
            f"""<div class="vg-card vg-today" style="--c:{colors[state.regime]}">
            <p class="kicker">{t("dash.current_regime", lang)} · {fmt_date(state.date, lang)}</p>
            <div class="wx"><span class="icon" aria-hidden="true">{WEATHER_ICON.get(state.regime, "")}</span>
            <div><div class="name">{t(f"weather.{state.regime}", lang)}{exp_badge}</div>
            <div class="reg">{t("bul.regime", lang, regime=reg(state.regime), prob=fmt_pct(p_now, lang))}</div></div></div>
            <p class="desc">{t(f"regime.{state.regime}.desc", lang)}</p>
            <div class="vg-signal{signal_cls}"><div class="head">{signal_head}</div>
            <div class="sub">{p_stress_line}</div></div></div>""",
            unsafe_allow_html=True,
        )
        if state.regime in EXPERIMENTAL:
            st.caption(t(f"experimental.{state.regime}", lang))
        st.caption(
            t(
                "dash.alarm_help",
                lang,
                score=fmt_pct(alarm["score"], lang),
                threshold=fmt_pct(alarm["threshold"], lang),
                days=alarm["confirm_days"],
            )
        )
        # Opens the concept behind today's regime in both Learn tabs (docs/LEARN.md).
        learn_card = REGIME_CARD.get(state.regime, "our_regimes")

        def _understand():
            for level in ("beginner", "pro"):
                learn_open_card(level, learn_card)
            st.toast(t("learn.understand_toast", lang), icon="📘")

        st.button(t("learn.understand", lang), key="learn_understand", on_click=_understand)
    with c2:
        st.subheader(t("dash.probabilities", lang))
        values = [state.probabilities[r] for r in regimes]
        fig = go.Figure(
            go.Bar(
                x=values,
                y=[reg(r) for r in regimes],
                orientation="h",
                marker_color=[colors[r] for r in regimes],
                text=[fmt_pct(v, lang) for v in values],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{y}: %{x:.1%}<extra></extra>",
            )
        )
        fig.update_xaxes(range=[0, 1.12], tickformat=".0%")
        fig.update_yaxes(autorange="reversed")
        st.plotly_chart(base_layout(fig, 220, showlegend=False), width="stretch", config=CHART_CONFIG)
        if (state.calibration.get("calibrator") or {}).get("calibrated"):
            st.caption(t("dash.calibrated", lang))

    st.subheader(t("dash.dimensions", lang))
    cols = st.columns(3)
    for col, dim in zip(cols, ["stress", "growth", "inflation"], strict=True):
        delta = state.scores[dim] - state.previous["scores"][dim]
        col.metric(
            t(f"dimension.{dim}", lang),
            fmt_num(state.scores[dim], lang),
            fmt_num(delta, lang),
            delta_color="inverse" if dim in ("stress", "inflation") else "normal",
        )
    st.caption(t("dash.dimension_help", lang))

    with st.expander(t("dash.states", lang)):
        rule = settings["regimes"]["rule"]
        st.markdown(t("dash.states_rule", lang, **{k: fmt_num(v, lang).lstrip("+") for k, v in rule.items()}))
        table = pipeline.state_map(model, as_of)
        if table is None:
            st.markdown(t("dash.states_none", lang))
        else:
            unsupervised = pipeline.unsupervised_model(model)
            st.markdown(t("dash.states_help", lang, model=t(f"model.{unsupervised}", lang)))
            dims = ["stress", "growth", "inflation"]
            labels = [t("dash.state_label", lang, n=i + 1, name=reg(row["name"])) for i, (_, row) in enumerate(table.iterrows())]
            st.dataframe(
                pd.DataFrame(
                    {
                        t("dash.state", lang): labels,
                        **{t(f"dimension.{d}", lang): table[d].map(lambda v: fmt_num(v, lang)) for d in dims},
                        t("dash.state_distance", lang): table["distance"].map(lambda v: fmt_num(v, lang).lstrip("+")),
                        t("dash.state_days", lang): table["days"],
                        t("dash.state_agreement", lang): table["purity"].map(lambda v: fmt_pct(v, lang)),
                    }
                ),
                hide_index=True,
                width="stretch",
            )
            fig = go.Figure()
            for r in regimes:
                fig.add_bar(
                    y=labels,
                    x=table[f"share_{r}"],
                    orientation="h",
                    name=reg(r),
                    marker_color=colors[r],
                    hovertemplate="%{y}<br>" + reg(r) + ": %{x:.0%}<extra></extra>",
                )
            fig.update_xaxes(range=[0, 1], tickformat=".0%")
            fig.update_yaxes(autorange="reversed")
            fig = base_layout(fig, 90 + 40 * len(table), barmode="stack")
            st.plotly_chart(fig.update_layout(legend_traceorder="normal"), width="stretch", config=CHART_CONFIG)
            st.caption(t("dash.states_shares", lang))

            # The three dimensions together: a dot every 5 days, colored by the regime the rule gives it.
            history = pipeline.scores.loc[:as_of].iloc[::5]
            rule_days = pipeline.labels.loc[history.index]
            fig = go.Figure()
            for r in regimes:
                pts = history[rule_days == r]
                fig.add_scatter3d(
                    x=pts["growth"],
                    y=pts["inflation"],
                    z=pts["stress"],
                    mode="markers",
                    name=reg(r),
                    marker=dict(size=2, color=colors[r], opacity=0.4),
                    hoverinfo="skip",
                )
            fig.add_scatter3d(
                x=table["growth"],
                y=table["inflation"],
                z=table["stress"],
                mode="markers+text",
                name=t("dash.state", lang),
                text=[str(i + 1) for i in range(len(table))],
                hovertext=labels,
                hoverinfo="text",
                marker=dict(size=7, color=TEXT, symbol="diamond"),
            )
            now = pipeline.scores.loc[as_of]
            fig.add_scatter3d(
                x=[now["growth"]],
                y=[now["inflation"]],
                z=[now["stress"]],
                mode="markers",
                name=fmt_date(as_of, lang),
                marker=dict(size=9, color=colors[state.regime], line=dict(color=TEXT, width=2)),
            )
            axes = {"xaxis": "growth", "yaxis": "inflation", "zaxis": "stress"}
            fig.update_layout(scene={k: dict(title=t(f"dimension.{d}", lang)) for k, d in axes.items()} | {"aspectmode": "cube"})
            st.plotly_chart(
                base_layout(fig, 520).update_layout(legend_itemsizing="constant"), width="stretch", config=CHART_CONFIG
            )
            st.caption(t("dash.states_cube", lang))

    # Why this regime (pfe_drai/explain.py, docs/EXPLAIN.md): template sentences, no generated text.
    explanation = get_explanation(provider, model, zone, as_of.date().isoformat(), threshold, load_mode)
    why = sentences(explanation, lang)
    st.subheader(t("explain.title", lang))
    st.markdown(why["rule"] + (f" {why['model']}" if why["model"] else ""))
    for dim in ["stress", "growth", "inflation"]:
        st.markdown(f"- {why['dimensions'][dim]}")
    fig = go.Figure()
    for dim in ["stress", "growth", "inflation"]:
        rows = explanation["dimensions"][dim]["contributions"]
        names = [t(f"feature.{r['feature']}", lang) for r in rows]
        fig.add_bar(
            y=names,
            x=[r["contribution"] for r in rows],
            orientation="h",
            name=t(f"dimension.{dim}", lang),
            marker_color=DIM_COLORS[dim],
            customdata=[[r["z"], r["change_week"]] for r in rows],
            hovertemplate="%{y}: %{x:+.2f} (z %{customdata[0]:+.2f}, 1w %{customdata[1]:+.2f})<extra></extra>",
        )
        fig.add_scatter(
            y=names,
            x=[r["week_ago"] for r in rows],
            mode="markers",
            name=t("explain.week_ago", lang),
            marker=dict(symbol="line-ns-open", size=14, color=TEXT, line=dict(width=2)),
            showlegend=dim == "stress",
            hovertemplate="%{y}: %{x:+.2f}<extra>" + t("explain.week_ago", lang) + "</extra>",
        )
    n_rows = sum(len(d["contributions"]) for d in explanation["dimensions"].values())
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(title=t("explain.contribution", lang))
    fig.add_vline(x=0, line_color=MUTED, line_width=1)
    st.plotly_chart(base_layout(fig, 90 + 30 * n_rows, bargap=0.3), width="stretch", config=CHART_CONFIG)
    in_scores = {f for d in dimension_inputs(pipeline.settings).values() for f in d}
    models_only = [t(f"feature.{f}", lang) for f in active_features(pipeline.settings) if f not in in_scores]
    only = t("explain.models_only", lang, names=", ".join(models_only)) if models_only else ""
    st.caption(f"{t('explain.intro', lang)} {only}".strip())

    st.subheader(t("explain.flip_title", lang))
    st.markdown(why["nearest"])
    for line in why["what_if"]:
        st.markdown(f"- {line}")
    st.caption(" ".join(x for x in (t("explain.what_if_help", lang), why["held"], why["hidden"]) if x))

    c1, c2 = st.columns(2)
    with c1:
        st.subheader(t("dash.changes", lang))
        prev = state.previous
        if prev["regime"] != state.regime:
            st.markdown(f"- {t('dash.regime_changed', lang, old=reg(prev['regime']), new=reg(state.regime))}")
        else:
            st.markdown(f"- {t('dash.regime_same', lang, regime=reg(state.regime))}")
        for r in regimes:
            old, new = prev["probabilities"][r], state.probabilities[r]
            if abs(new - old) >= 0.05:
                st.markdown(f"- {t('dash.prob_move', lang, regime=reg(r), old=fmt_pct(old, lang), new=fmt_pct(new, lang))}")
        moves = {k: state.drivers[k] - prev["drivers"][k] for k in state.drivers}
        for k, v in sorted(moves.items(), key=lambda kv: -abs(kv[1]))[:3]:
            st.markdown(f"- {t(f'feature.{k}', lang)} : {fmt_num(v, lang)}")
    with c2:
        st.subheader(t("explain.alarm_title", lang))
        if why["alarm"]:
            st.markdown(why["alarm"])
        st.caption(why["occlusion"])
        for line in why["occlusion_items"]:
            st.markdown(f"- {line}")

    # Outlook from history (pfe_drai/outlook.py, docs/OUTLOOK.md): base rates of the displayed path, never a forecast.
    view = get_outlook(provider, model, zone, as_of.date().isoformat(), load_mode)
    said = outlook_sentences(view, lang)
    st.subheader(t("outlook.title", lang))
    st.markdown(f"**{said['so_far']}**")
    for key in ("usual", "reached", "next"):
        if said[key]:
            st.markdown(f"- {said[key]}")
    for note in said["notes"]:
        st.warning(note, icon="⚠️")
    c1, c2 = st.columns(2)
    past = [s for s in view["spells"] if s["complete"] and s["regime"] == view["regime"]]
    age = view["current"]["market_days"]
    with c1:
        if past:
            fig = go.Figure(
                go.Scatter(
                    x=[s["market_days"] for s in past],
                    y=[0] * len(past),
                    mode="markers",
                    marker=dict(size=14, color=colors[view["regime"]], opacity=0.75, line=dict(color=TEXT, width=1)),
                    customdata=[[fmt_date(s["start"], lang), fmt_date(s["end"], lang)] for s in past],
                    hovertemplate="%{customdata[0]} → %{customdata[1]}: %{x}<extra></extra>",
                )
            )
            fig.add_vline(x=age, line_color=TEXT, line_dash="dash", line_width=2)
            fig.add_annotation(
                x=age, y=0.8, text=t("outlook.today", lang, days=age), showarrow=False, yanchor="bottom", xanchor="left", xshift=6
            )
            fig.update_yaxes(visible=False, range=[-1, 1.4])
            fig.update_xaxes(title=t("outlook.lengths", lang), rangemode="tozero")
            st.plotly_chart(base_layout(fig, 200, showlegend=False), width="stretch", config=CHART_CONFIG)
    with c2:
        info = view["next"][view["regime"]]
        if info["ended"]:
            others = [r for r in regimes if r != view["regime"]]
            shares = [info["to"][r]["share"] for r in others]
            fig = go.Figure(
                go.Bar(
                    x=shares,
                    y=[reg(r) for r in others],
                    orientation="h",
                    marker_color=[colors[r] for r in others],
                    text=[f"{fmt_pct(v, lang)} ({info['to'][r]['count']})" for r, v in zip(others, shares, strict=True)],
                    textposition="outside",
                    cliponaxis=False,
                    hovertemplate="%{y}: %{x:.0%}<extra></extra>",
                )
            )
            fig.update_xaxes(range=[0, 1.2], tickformat=".0%", title=t("outlook.next_chart", lang))
            fig.update_yaxes(autorange="reversed")
            st.plotly_chart(base_layout(fig, 200, showlegend=False), width="stretch", config=CHART_CONFIG)
    st.caption(said["caveat"])
    with st.expander(t("outlook.all", lang)):
        rows = []
        for r in regimes:
            d, n = view["duration"][r], view["next"][r]
            row = {
                t("outlook.col.regime", lang): reg(r),
                t("outlook.col.spells", lang): d["spells"],
                t("outlook.col.median", lang): "–" if d["median"] is None else f"{d['median']:.0f}",
                t("outlook.col.range", lang): "–" if d["median"] is None else f"{d['q25']:.0f}–{d['q75']:.0f}",
                t("outlook.col.ended", lang): n["ended"],
            }
            for o in regimes:
                share = n["to"].get(o, {}).get("share")
                row[t("outlook.col.to", lang, regime=reg(o))] = "" if o == r else ("–" if share is None else fmt_pct(share, lang))
            rows.append(row)
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.markdown(f"**{t('outlook.spell_list', lang)}**")
        first_cut = f" {t('outlook.cut', lang)}"
        cut_note = lambda s: "" if s["complete"] or s["next"] is None else first_cut  # noqa: E731
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        t("outlook.col.regime", lang): reg(s["regime"]),
                        t("outlook.col.start", lang): fmt_date(s["start"], lang) + cut_note(s),
                        t("outlook.col.end", lang): t("outlook.running", lang) if s["next"] is None else fmt_date(s["end"], lang),
                        t("outlook.col.days", lang): s["market_days"],
                        t("outlook.col.next", lang): "" if s["next"] is None else reg(s["next"]),
                    }
                    for s in reversed(view["spells"])
                ]
            ),
            hide_index=True,
            width="stretch",
            height=320,
        )

    st.subheader(t("dash.timeline", lang))
    equity = pipeline.prices["equity"].loc[probs.index[0] : as_of]
    path = probs.loc[:as_of].idxmax(axis=1)
    fig = go.Figure()
    block = (path != path.shift()).cumsum()
    add_bands(
        fig,
        (
            band(seg.index[0], seg.index[-1] + pd.Timedelta(days=1), colors[seg.iloc[0]], 0.22, layer="below")
            for _, seg in path.groupby(block)
        ),
    )
    fig.add_scatter(
        x=equity.index,
        y=equity.values,
        mode="lines",
        line=dict(color=TEXT, width=2),
        name=t("dash.equity_index", lang),
        hovertemplate="%{x|%d/%m/%Y}: %{y:.0f}<extra></extra>",
    )
    fig.update_xaxes(type="date")
    fig.update_yaxes(type="log")
    fig.update_xaxes(
        rangeselector=dict(
            buttons=[
                dict(count=1, label="1a" if lang == "fr" else "1y", step="year", stepmode="backward"),
                dict(count=5, label="5a" if lang == "fr" else "5y", step="year", stepmode="backward"),
                dict(step="all", label="Tout" if lang == "fr" else "All"),
            ]
        )
    )
    st.plotly_chart(base_layout(fig, 420, hovermode="x unified", showlegend=False), width="stretch", config=CHART_CONFIG)
    st.markdown(
        " ".join(
            f"<span class='chip' style='border-color:{colors[r]}'><span style='color:{colors[r]}'>■</span> {reg(r)}</span>"
            for r in regimes
        ),
        unsafe_allow_html=True,
    )

# ================================================================ WORLD MARKETS
STATE_COLORS = theme.states
MAP_BG, MAP_LAND, MAP_BORDER, MAP_TEXT = theme.map_bg, theme.map_land, theme.map_border, theme.map_text
REGION_VIEW = {
    "world": dict(projection_type="natural earth", lataxis_range=[-58, 84], lonaxis_range=[-180, 180]),
    "europe": dict(projection_type="mercator", lataxis_range=[34, 70], lonaxis_range=[-28, 48]),
    "americas": dict(projection_type="mercator", lataxis_range=[-50, 62], lonaxis_range=[-135, -30]),
    "asia": dict(projection_type="mercator", lataxis_range=[-45, 52], lonaxis_range=[30, 158]),
}


def fmt_ret(value: float, lang: str) -> str:
    if value != value:  # NaN
        return "–"
    text = f"{value * 100:+.1f}"
    return f"{text.replace('.', ',')} %" if lang == "fr" else f"{text}%"


def fmt_c(value: float, lang: str) -> str:
    """A correlation or beta, two decimals, no sign."""
    if value != value:
        return "–"
    return f"{value:.2f}".replace(".", ",") if lang == "fr" else f"{value:.2f}"


def fmt_pts(value: float, lang: str) -> str:
    """A difference of returns, in percentage points."""
    if value != value:
        return "–"
    text = f"{value * 100:+.1f}"
    return f"{text.replace('.', ',')} pt" if lang == "fr" else f"{text} pt"


def state_chip(code, lang: str) -> str:
    label = t(f"world.state.{code or 'none'}", lang)
    color = STATE_COLORS[code]
    return f"<span class='chip' style='border-color:{color}'><span style='color:{color}'>■</span> {label}</span>"


# ================================================================ LEARN (beginner and pro)
if zone == "us":
    learn_ctx = LearnContext(
        lang=lang,
        theme=theme,
        provider=provider,
        state=state,
        regimes=pipeline.regimes(model),
        regime_colors=colors,
        style=base_layout,
    )
for level, key in (("beginner", "learn_b"), ("pro", "learn_p")):
    if key not in tabs:
        continue
    tab = tabs[key]
    with tab:
        if zone != "us":
            st.info(t("learn.us_only", lang))
            continue
        try:
            render_learn(level, learn_ctx)
        except Exception as exc:  # noqa: BLE001 - show the reason, keep the other tabs working
            st.error(f"{type(exc).__name__}: {exc}")

if "world" in tabs:
    with tabs["world"]:
        w_cfg = settings["world"]
        markets = load_markets(settings)
        by_market = {m.id: m for m in markets}
        try:
            w_prices, w_ind, w_errors = get_world(provider, OFFLINE)
        except Exception as exc:  # noqa: BLE001 - show the reason, keep the other tabs working
            st.error(f"{type(exc).__name__}: {exc}")
            w_prices = None
        if w_prices is not None and w_prices.empty:  # offline before any world download was saved
            st.info(t("app.offline_world", lang))
            w_prices = None

        if w_prices is not None:
            first_day, last_day = w_prices.index[0].date(), w_prices.index[-1].date()
            # The data range moves (new close, another source): keep a stored date inside it, or the widget raises.
            stored = st.session_state.get("world_date", as_of.date())
            st.session_state["world_date"] = min(max(stored, first_day), last_day)
            replay = {
                r["date"].date(): r["name"][lang] for r in load_replay(settings) if first_day <= r["date"].date() <= last_day
            }

            def _replay():
                pick = st.session_state.get("world_replay")
                if pick is not None:
                    st.session_state["world_date"] = pick

            c = st.columns([2.9, 3.0, 1.0, 1.1, 1.5])
            mode = (
                c[0].segmented_control(
                    t("world.mode", lang),
                    ["stress", "returns", "link"],
                    default="stress",
                    format_func=lambda x: t(f"world.mode.{x}", lang),
                )
                or "stress"
            )
            horizon = (
                (c[1].segmented_control(t("world.horizon", lang), HORIZONS, default="1M") or "1M") if mode != "link" else "1M"
            )
            region = c[2].selectbox(t("world.region", lang), REGIONS, format_func=lambda x: t(f"world.region.{x}", lang))
            c[3].date_input(t("world.date", lang), min_value=first_day, max_value=last_day, key="world_date")
            c[4].selectbox(
                t("world.replay", lang),
                [None, *replay],
                format_func=lambda d: "–" if d is None else f"{replay[d]} ({fmt_date(d, lang)})",
                key="world_replay",
                on_change=_replay,
            )
            link_cfg = w_cfg["link"]
            currency, measure, window = "usd", "corr", link_cfg["windows"][-1]
            if mode == "returns":
                currency = (
                    st.segmented_control(
                        t("world.currency", lang), CURRENCIES, default="usd", format_func=lambda x: t(f"world.currency.{x}", lang)
                    )
                    or "usd"
                )
            elif mode == "link":
                x = st.columns([2, 2, 6])
                measure = (
                    x[0].segmented_control(
                        t("world.link.measure", lang),
                        ["corr", "beta"],
                        default="corr",
                        format_func=lambda v: t(f"world.link.measure.{v}", lang),
                    )
                    or "corr"
                )
                window = (
                    x[1].segmented_control(
                        t("world.link.window", lang),
                        link_cfg["windows"],
                        default=link_cfg["windows"][-1],
                        format_func=lambda d: t("world.link.days", lang, days=d),
                    )
                    or link_cfg["windows"][-1]
                )
            day = w_prices.index[w_prices.index.searchsorted(pd.Timestamp(st.session_state["world_date"]), side="right") - 1]
            snap = snapshot(w_prices, w_ind, markets, day, horizon, w_cfg["stale_days"])
            names = {m.id: m.name[lang] for m in markets}

            # Display extras, joined to the snapshot only in their own view (the default table is unchanged).
            local, fx_last = currency == "local", None
            if local:
                try:
                    w_rates, fx_errors, fx_last = get_world_fx(provider, OFFLINE)
                    snap = snap.join(local_view(w_prices, w_rates, markets, day, horizon, w_cfg["vol_window"]))
                    if fx_errors:
                        st.warning(t("world.errors", lang, markets=", ".join(fx_errors.values())))
                except Exception as exc:  # noqa: BLE001 - say why, fall back to USD
                    st.error(f"{type(exc).__name__}: {exc}")
                    local = False
            ret_col = "return_local" if local else "return"
            shown = snap[ret_col]
            link_stats = None
            if mode == "link":
                link_stats = get_world_link(provider, OFFLINE)
                snap = snap.join(link_snapshot(link_stats, markets, w_prices, day, window, w_cfg["stale_days"]))

            # ---- headline numbers
            known = snap["state"].notna().sum()
            m = st.columns(4)
            m[0].metric(t("world.in_stress", lang), f"{(snap['state'] == 'stress').sum()} / {known}")
            m[1].metric(t("world.in_elevated", lang), f"{(snap['state'] == 'elevated').sum()} / {known}")
            if mode == "link":
                avg = link_stats.avg_corr[window].loc[:day].dropna()
                m[2].metric(t("world.avg_corr", lang, days=window), fmt_c(float(avg.iloc[-1]), lang) if len(avg) else "–")
            else:
                m[2].metric(t("world.median_return", lang, horizon=horizon), fmt_ret(shown.median(), lang))
            if probs.index[0] <= day:
                m[3].metric(t("world.us_regime", lang), reg(probs.loc[:day].iloc[-1].idxmax()))
            else:
                m[3].metric(t("world.us_regime", lang), "–", t("world.us_regime_none", lang), delta_color="off")

            # ---- map
            ids = list(snap.index)
            state_label = {code: t(f"world.state.{code or 'none'}", lang) for code in [*STATES, None]}
            hover = [
                f"<b>{names[i]}</b> · {r['ticker']}<br>{state_label[r['state']]}"
                f"<br>{horizon}: {fmt_ret(r[ret_col], lang)}"
                + (f"<br>{t('world.fx_effect', lang)}: {fmt_pts(r['currency'], lang)}" if local else "")
                + f"<br>{t('world.drawdown', lang)}: {fmt_ret(r['drawdown'], lang)}"
                for i, r in snap.iterrows()
            ]
            if mode == "link":
                hover = [
                    f"<b>{names[i]}</b> · {r['ticker']}<br>{t('world.col.corr', lang)}: {fmt_c(r['corr'], lang)}"
                    f"<br>{t('world.col.beta', lang)}: {fmt_c(r['beta'], lang)}"
                    f"<br>{t('world.col.corr_stress', lang)}: {fmt_c(r['corr_stress'], lang)}"
                    f"<br>{t('world.col.corr_calm', lang)}: {fmt_c(r['corr_calm'], lang)}"
                    for i, r in snap.iterrows()
                ]
            fig = go.Figure()
            if mode == "link":
                z = snap[measure]
                fig.add_choropleth(
                    locations=ids,
                    z=z,
                    zmin=0,
                    zmax=1 if measure == "corr" else 1.5,
                    colorscale=[[0, theme.map_neutral], [1, theme.accent]],
                    colorbar=dict(
                        title=dict(text=t(f"world.link.measure.{measure}", lang), font_color=MAP_TEXT),
                        tickfont_color=MAP_TEXT,
                        len=0.6,
                        thickness=12,
                        x=0.99,
                    ),
                    text=hover,
                    hovertemplate="%{text}<extra></extra>",
                    marker_line_color=MAP_BG,
                    marker_line_width=0.6,
                )
                title = t(
                    "world.map_title_link",
                    lang,
                    measure=t(f"world.link.measure.{measure}", lang),
                    days=window,
                    date=fmt_date(day, lang),
                )
            elif mode == "returns":
                z = shown * 100
                lim = max(1.0, float(z.abs().quantile(0.9))) if z.notna().any() else 1.0
                fig.add_choropleth(
                    locations=ids,
                    z=z,
                    zmin=-lim,
                    zmax=lim,
                    colorscale=[[0, STATE_COLORS["stress"]], [0.5, theme.map_neutral], [1, STATE_COLORS["calm"]]],
                    colorbar=dict(
                        title=dict(text="%", font_color=MAP_TEXT), tickfont_color=MAP_TEXT, len=0.6, thickness=12, x=0.99
                    ),
                    text=hover,
                    hovertemplate="%{text}<extra></extra>",
                    marker_line_color=MAP_BG,
                    marker_line_width=0.6,
                )
                title = t(
                    "world.map_title_returns_local" if local else "world.map_title_returns",
                    lang,
                    horizon=horizon,
                    date=fmt_date(day, lang),
                )
            else:
                code = snap["state"].map({"calm": 0, "elevated": 1, "stress": 2}).fillna(3)
                steps = [STATE_COLORS[s] for s in [*STATES, None]]
                fig.add_choropleth(
                    locations=ids,
                    z=code,
                    zmin=0,
                    zmax=3,
                    colorscale=[[k / 4 + e / 4, col] for k, col in enumerate(steps) for e in (0, 1)],
                    showscale=False,
                    text=hover,
                    hovertemplate="%{text}<extra></extra>",
                    marker_line_color=MAP_BG,
                    marker_line_width=0.6,
                )
                title = t("world.map_title_stress", lang, date=fmt_date(day, lang))
            # Labels: tickers (and returns); small European and Asian markets only when zoomed in.
            small = {i for i in ids if by_market[i].region == "europe"} | {"KOR", "TWN"}
            label_ids = [i for i in ids if region != "world" or i not in small]
            fig.add_scattergeo(
                locations=label_ids,
                text=[
                    snap.loc[i, "ticker"]
                    + (f" {fmt_ret(snap.loc[i, ret_col], lang)}" if mode == "returns" else "")
                    + (
                        f" {fmt_c(snap.loc[i, measure], lang)}"
                        if mode == "link" and snap.loc[i, measure] == snap.loc[i, measure]
                        else ""
                    )
                    for i in label_ids
                ],
                mode="text",
                textfont=dict(color="#ffffff", size=11, family="Arial Black, Arial"),
                hoverinfo="skip",
            )
            selected = st.session_state.get("world_market", "USA")
            if selected in ids:
                fig.add_choropleth(
                    locations=[selected],
                    z=[0],
                    colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]],
                    showscale=False,
                    marker_line_color="#ffffff",
                    marker_line_width=2.5,
                    hoverinfo="skip",
                )
            fig.update_geos(
                showframe=False,
                showcoastlines=False,
                showland=True,
                landcolor=MAP_LAND,
                showcountries=True,
                countrycolor=MAP_BORDER,
                showlakes=False,
                showocean=True,
                oceancolor=MAP_BG,
                bgcolor=MAP_BG,
                **REGION_VIEW[region],
            )
            fig.update_layout(
                height=540,
                margin=dict(l=0, r=0, t=44, b=0),
                paper_bgcolor=MAP_BG,
                title=dict(text=title, x=0.012, y=0.975, font=dict(color=MAP_TEXT, size=16)),
                showlegend=False,
                hoverlabel=dict(font_size=13),
            )
            event = st.plotly_chart(
                fig, width="stretch", config=CHART_CONFIG, on_select="rerun", selection_mode="points", key="world_map"
            )
            clicked = [p.get("location") for p in (event.selection.points if event else []) if p.get("location") in by_market]
            if clicked and clicked[0] != st.session_state.get("world_last_click"):
                st.session_state["world_last_click"] = clicked[0]
                st.session_state["world_market"] = clicked[0]
                st.rerun()
            if mode == "stress":
                st.markdown(" ".join(state_chip(s, lang) for s in [*STATES, None]), unsafe_allow_html=True)
            st.caption(t("world.data_note", lang))
            if local:
                pending = int((snap["fx_status"] == "pending").sum())
                st.caption(t("world.fx_note", lang))
                if pending:
                    st.warning(
                        t("world.fx_pending", lang, n=pending, date=fmt_date(fx_last, lang) if fx_last is not None else "–")
                    )
            if mode == "link":
                st.caption(t("world.link_note", lang, days=link_cfg["return_days"]))
            if w_errors:
                st.warning(t("world.errors", lang, markets=", ".join(w_errors.values())))

            # ---- one market
            c1, c2 = st.columns([1.15, 1])
            with c1:
                sel = st.selectbox(
                    t("world.click_hint", lang),
                    ids,
                    index=ids.index(selected) if selected in ids else 0,
                    format_func=lambda i: f"{names[i]} ({by_market[i].ticker})",
                )
                st.session_state["world_market"] = sel
                mk, row = by_market[sel], snap.loc[sel]
                since = f" · {t('world.since', lang, date=fmt_date(row['since'], lang))}" if row["since"] is not None else ""
                st.markdown(f"{state_chip(row['state'], lang)}{since}", unsafe_allow_html=True)
                st.caption(t("world.proxy", lang, ticker=mk.ticker, tracks=mk.tracks, benchmark=mk.benchmark))
                k = st.columns(4)
                k[0].metric(
                    t("world.close", lang), "–" if row["close"] != row["close"] else f"{row['close']:,.2f}".replace(",", " ")
                )
                k[1].metric(t("world.return", lang, horizon=horizon), fmt_ret(row[ret_col], lang))
                k[2].metric(t("world.vol", lang), "–" if row["vol"] != row["vol"] else fmt_pct(row["vol"], lang))
                k[3].metric(t("world.drawdown", lang), fmt_ret(row["drawdown"], lang))
                if row["vol_pct"] == row["vol_pct"]:
                    st.caption(f"{t('world.vol_pct', lang)} : {fmt_pct(row['vol_pct'], lang)}")
                if local:
                    if row["fx_status"] == "pending":
                        st.caption(t("world.fx_pending_one", lang))
                    else:
                        vol_local = "–" if row["vol_local"] != row["vol_local"] else fmt_pct(row["vol_local"], lang)
                        st.caption(
                            f"{t('world.fx_effect', lang)} : {fmt_pts(row['currency'], lang)} · "
                            f"{t('world.vol_local', lang)} : {vol_local}"
                        )
                if mode == "link" and sel != "USA":
                    q = st.columns(4)
                    q[0].metric(t("world.col.corr", lang), fmt_c(row["corr"], lang))
                    q[1].metric(t("world.col.beta", lang), fmt_c(row["beta"], lang))
                    q[2].metric(t("world.col.corr_stress", lang), fmt_c(row["corr_stress"], lang))
                    q[3].metric(t("world.col.corr_calm", lang), fmt_c(row["corr_calm"], lang))
                    st.caption(
                        t(
                            "world.link_lag",
                            lang,
                            same=fmt_c(row["corr_1d"], lang),
                            follows=fmt_c(row["follows"], lang),
                            leads=fmt_c(row["leads"], lang),
                            days=int(row["stress_days"]) if row["stress_days"] == row["stress_days"] else 0,
                        )
                    )
                price = w_prices[sel].loc[day - pd.DateOffset(years=3) : day].dropna()
                path = w_ind["state"][sel].reindex(price.index)
                fig = go.Figure()
                block = (path != path.shift()).cumsum()
                add_bands(
                    fig,
                    (
                        band(
                            seg.index[0],
                            seg.index[-1] + pd.Timedelta(days=1),
                            STATE_COLORS[STATES[int(seg.iloc[0])]],
                            0.25,
                            layer="below",
                        )
                        for _, seg in path.groupby(block)
                        if seg.iloc[0] in (1, 2)
                    ),
                )
                fig.add_scatter(
                    x=price.index,
                    y=price.values,
                    mode="lines",
                    line=dict(color=TEXT, width=1.8),
                    hovertemplate="%{x|%d/%m/%Y}: %{y:.2f}<extra></extra>",
                )
                fig.update_xaxes(type="date")
                fig.update_layout(title=dict(text=t("world.price_chart", lang, name=names[sel], ticker=mk.ticker), font_size=14))
                st.plotly_chart(
                    base_layout(fig, 330, showlegend=False, hovermode="x unified"), width="stretch", config=CHART_CONFIG
                )
                if sel == "USA":
                    st.caption(t("world.us_note", lang))
            with c2:
                b = breadth(w_ind["state"]).loc[:day]
                fig = go.Figure()
                for s in ["stress", "elevated"]:
                    fig.add_scatter(
                        x=b.index,
                        y=b[s],
                        stackgroup="one",
                        name=t(f"world.state.{s}", lang),
                        line=dict(width=0.5, color=STATE_COLORS[s]),
                        hovertemplate=f"{t(f'world.state.{s}', lang)}: %{{y:.0%}}<extra></extra>",
                    )
                us = probs["stress"].loc[:day]
                fig.add_scatter(
                    x=us.index,
                    y=us.values,
                    name=t("world.us_stress_prob", lang),
                    line=dict(color=TEXT, width=1.2),
                    hovertemplate=f"{t('world.us_stress_prob', lang)}: %{{y:.0%}}<extra></extra>",
                )
                if mode == "link":
                    # The usual "correlations rise in crises" picture, on the breadth chart's own 0-1 scale.
                    avg = link_stats.avg_corr[window].loc[:day].dropna()
                    us_stress = (w_ind["state"]["USA"] == 2).loc[:day]
                    add_bands(
                        fig,
                        (
                            band(seg.index[0], seg.index[-1] + pd.Timedelta(days=1), STATE_COLORS["stress"], 0.12, layer="below")
                            for _, seg in us_stress.groupby((us_stress != us_stress.shift()).cumsum())
                            if seg.iloc[0]
                        ),
                    )
                    fig.add_scatter(
                        x=avg.index,
                        y=avg.values,
                        name=t("world.avg_corr", lang, days=window),
                        line=dict(color=DIM_COLORS["stress"], width=2.2),
                        hovertemplate=f"{t('world.avg_corr', lang, days=window)}: %{{y:.2f}}<extra></extra>",
                    )
                fig.update_yaxes(range=[0, 1], tickformat=".0%" if mode != "link" else ".1f")
                fig.update_xaxes(type="date", range=[day - pd.DateOffset(years=5), day])
                fig.update_layout(title=dict(text=t("world.breadth", lang), font_size=14))
                st.plotly_chart(base_layout(fig, 420, hovermode="x unified"), width="stretch", config=CHART_CONFIG)
                st.caption(t("world.breadth_help", lang))
                if mode == "link":
                    st.caption(t("world.avg_corr_help", lang))

            # ---- every market
            st.subheader(t("world.table", lang))
            order = snap.assign(_s=snap["state"].map({"stress": 0, "elevated": 1, "calm": 2}).fillna(3)).sort_values(
                ["_s", ret_col]
            )
            table = pd.DataFrame(
                {
                    t("world.col.market", lang): [names[i] for i in order.index],
                    t("world.col.ticker", lang): order["ticker"],
                    t("world.state", lang): order["state"].map(lambda s: t(f"world.state.{s or 'none'}", lang)),
                    t("world.return", lang, horizon=horizon): order[ret_col] * 100,
                    t("world.vol", lang): order["vol"] * 100,
                    t("world.vol_pct", lang): order["vol_pct"] * 100,
                    t("world.drawdown", lang): order["drawdown"] * 100,
                    t("world.col.since", lang): order["since"].map(lambda d: fmt_date(d, lang) if d else "–"),
                }
            )
            pct = st.column_config.NumberColumn(format="%.1f %%")
            config = {col: pct for col in table.columns[3:7]}
            if local:
                table[t("world.fx_effect", lang)] = order["currency"] * 100
                table[t("world.vol_local", lang)] = order["vol_local"] * 100
                config |= {
                    t("world.fx_effect", lang): st.column_config.NumberColumn(format="%+.1f pt"),
                    t("world.vol_local", lang): pct,
                }
            if mode == "link":
                two = st.column_config.NumberColumn(format="%.2f")
                for key in ["corr", "beta", "corr_stress", "corr_calm", "follows", "leads"]:
                    table[t(f"world.col.{key}", lang)] = order[key]
                    config[t(f"world.col.{key}", lang)] = two
                table[t("world.col.stress_days", lang)] = order["stress_days"]
            st.dataframe(
                table,
                hide_index=True,
                width="stretch",
                height=36 * (len(table) + 1) + 3,
                column_config=config,
            )
            st.download_button(
                t("world.download", lang),
                order.drop(columns="_s").to_csv(),
                f"world-{day.date()}-{horizon}.csv",
                "text/csv",
            )
            with st.expander(t("world.method", lang)):
                st.markdown(
                    t(
                        "world.method_text",
                        lang,
                        stress_pct=round((1 - w_cfg["stress"]["vol_percentile"]) * 100),
                        elevated_pct=round((1 - w_cfg["elevated"]["vol_percentile"]) * 100),
                        dd=fmt_pct(w_cfg["stress"]["drawdown"], lang),
                        days=w_cfg["confirm_days"],
                    )
                )
                st.markdown(
                    t(
                        "world.extras_method",
                        lang,
                        windows=" / ".join(map(str, link_cfg["windows"])),
                        days=link_cfg["return_days"],
                    )
                )

# ================================================================ HISTORY
if "hist" in tabs:
    with tabs["hist"]:
        result = evaluate(
            probs,
            pipeline.prices["equity"],
            pipeline.episodes,
            pipeline.settings,
            truth=pipeline.truth,
            rule=pipeline.labels,
            score=pipeline.alarm_score(model),
        )
        targets = settings["validation"]["targets"]
        st.subheader(t("hist.metrics", lang))
        st.caption(
            t("hist.targets", lang, latency=targets["max_median_latency_days"], fp=targets["max_false_positives_per_year"])
        )
        m = st.columns(5)
        lat = result["median_latency"]
        m[0].metric(
            t("hist.median_latency", lang),
            t("hist.latency_unit", lang, value=f"{lat:.0f}") if lat == lat else "–",
            t("hist.target_met", lang) if result["meets_latency_target"] else t("hist.target_missed", lang),
            delta_color="normal" if result["meets_latency_target"] else "inverse",
        )
        m[1].metric(
            t("hist.false_positives", lang),
            fmt_num(result["false_positives_per_year"], lang).lstrip("+"),
            t("hist.target_met", lang) if result["meets_fp_target"] else t("hist.target_missed", lang),
            delta_color="normal" if result["meets_fp_target"] else "inverse",
        )
        m[2].metric(t("hist.detected", lang), f"{result['detected']} / {result['n_episodes']}")
        m[3].metric(t("hist.ece", lang), fmt_num(result["ece"], lang, 3).lstrip("+"))
        if "accuracy_truth" in result:
            m[4].metric(t("hist.accuracy_truth", lang), fmt_pct(result["accuracy_truth"], lang))
        else:
            m[4].metric(t("hist.switches", lang), f"{result['switches_per_year']:.1f}")

        st.subheader(t("hist.regime_probabilities", lang))
        fig = go.Figure()
        for r in regimes:
            fig.add_scatter(
                x=probs.index,
                y=probs[r],
                stackgroup="one",
                name=reg(r),
                line=dict(width=0.5, color=colors[r]),
                hovertemplate=f"{reg(r)}: %{{y:.0%}}<extra></extra>",
            )
        fig.update_yaxes(range=[0, 1], tickformat=".0%")
        st.plotly_chart(base_layout(fig, 320, hovermode="x unified"), width="stretch", config=CHART_CONFIG)

        c1, c2 = st.columns([1.4, 1])
        with c1:
            st.subheader(t("hist.episodes", lang))
            ep = settings["validation"]["episodes"]
            st.caption(t("hist.episode_rule", lang, dd=fmt_pct(ep["drawdown_threshold"], lang), q=int(ep["vol_quantile"] * 100)))
            table = result["episodes"].copy()
            if len(table):
                table = pd.DataFrame(
                    {
                        t("hist.col.start", lang): table["start"].map(lambda d: fmt_date(d, lang)),
                        t("hist.col.end", lang): table["end"].map(lambda d: fmt_date(d, lang)),
                        t("hist.col.trigger", lang): table["trigger"].map(lambda x: t(f"hist.trigger.{x}", lang)),
                        t("hist.col.drawdown", lang): table["max_drawdown"].map(lambda v: fmt_pct(v, lang, 1)),
                        t("hist.col.latency", lang): table["latency_days"].map(
                            lambda v: t("hist.not_detected", lang) if pd.isna(v) else f"{v:+.0f}"
                        ),
                    }
                )
                st.dataframe(table, hide_index=True, width="stretch")
            st.caption(t("hist.latency_help", lang))
        with c2:
            st.subheader(t("hist.calibration", lang))
            # As known on the chosen date: out-of-sample days whose outcome was already known.
            cal = calibration_report(probs["stress"], pipeline.episodes, pipeline.settings, until=as_of)
            curves = [(t("hist.cal.calibrated", lang), cal, colors["stress"])]
            score = pipeline.alarm_score(model)
            raw = None
            if not score.equals(probs["stress"]):
                raw = calibration_report(score, pipeline.episodes, pipeline.settings, until=as_of)
                curves.append((t("hist.cal.raw", lang), raw, MUTED))
            fig = go.Figure()
            fig.add_scatter(
                x=[0, 1], y=[0, 1], mode="lines", line=dict(color=MUTED, dash="dot", width=1), showlegend=False, hoverinfo="skip"
            )
            for name, report, color in curves:
                rel = report["reliability"]
                fig.add_scatter(
                    x=rel["predicted"],
                    y=rel["observed"],
                    mode="lines+markers",
                    name=name,
                    marker=dict(size=6 + 18 * (rel["count"] / max(rel["count"].max(), 1)) ** 0.5, color=color),
                    line=dict(color=color, width=2, dash="solid" if color != MUTED else "dash"),
                    customdata=rel["count"],
                    hovertemplate=f"{name}<br>%{{x:.0%}} → %{{y:.0%}} (n=%{{customdata}})<extra></extra>",
                )
            fig.update_xaxes(title=t("hist.predicted", lang), range=[0, 1], tickformat=".0%")
            fig.update_yaxes(title=t("hist.observed", lang), range=[0, 1], tickformat=".0%")
            fig = base_layout(fig, 360)
            fig.update_layout(legend=dict(orientation="h", y=-0.32))
            st.plotly_chart(fig, width="stretch", config=CHART_CONFIG)
            if raw is not None and cal["n_days"]:
                st.caption(
                    t(
                        "hist.cal.scores",
                        lang,
                        brier=fmt_num(cal["brier"], lang, 3).lstrip("+"),
                        brier_raw=fmt_num(raw["brier"], lang, 3).lstrip("+"),
                        ece=fmt_num(cal["ece"], lang, 3).lstrip("+"),
                        ece_raw=fmt_num(raw["ece"], lang, 3).lstrip("+"),
                        days=cal["n_days"],
                    )
                )
            st.caption(t("hist.calibration_help", lang, h=settings["validation"]["calibration"]["target_horizon_days"]))

        st.subheader(t("hist.compare", lang))
        rows = []
        for m_name in available_models():
            r = evaluate(
                get_probs(provider, m_name, zone, load_mode),
                pipeline.prices["equity"],
                pipeline.episodes,
                pipeline.settings,
                truth=pipeline.truth,
                rule=pipeline.labels,
                score=pipeline.alarm_score(m_name),
            )
            rows.append(
                {
                    t("app.model", lang): t(f"model.{m_name}", lang),
                    t("hist.median_latency", lang): r["median_latency"],
                    t("hist.false_positives", lang): round(r["false_positives_per_year"], 2),
                    t("hist.detected", lang): f"{r['detected']} / {r['n_episodes']}",
                    t("hist.brier", lang): round(r["brier"], 3),
                    t("hist.ece", lang): round(r["ece"], 3),
                    t("hist.switches", lang): round(r["switches_per_year"], 1),
                    **({t("hist.accuracy_truth", lang): fmt_pct(r["accuracy_truth"], lang)} if "accuracy_truth" in r else {}),
                }
            )
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

        st.subheader(t("hist.track_record", lang))
        index_path = resolve(settings["publish"]["dir"]) / "index.csv"
        if index_path.exists():
            st.dataframe(pd.read_csv(index_path).iloc[::-1], hide_index=True, width="stretch")
        else:
            st.info(t("hist.no_track_record", lang))

# ================================================================ STORM REPLAY
with tab_replay:
    # The proof, live: the bulletins as they were published around a real storm (publish/replay.py). Nothing is
    # recomputed; each day is the sealed entry of that evening, with when it went out and its fingerprint.
    st.subheader(t("rp.title", lang))
    st.caption(t("rp.intro", lang))
    us_live = read_live(resolve(settings["publish"]["dir"]))
    storms = storm_replay.live_episodes(global_board.read_scorecard(settings))
    if not storms:
        st.info(t("rp.none", lang))
    else:
        storm = storms[0]
        if len(storms) > 1:
            pick = st.selectbox(t("rp.pick", lang), [e["start"] for e in storms], format_func=lambda d: fmt_date(d, lang))
            storm = next(e for e in storms if e["start"] == pick)
        days = storm_replay.window(us_live, storm["start"])
        alarm_day = storm_replay.first_alarm(days, storm["start"])
        lead = storm.get("latency_days")
        k1, k2, k3 = st.columns(3)
        k1.metric(t("rp.k.alarm", lang), fmt_date(alarm_day["date"], lang) if alarm_day else "–")
        k2.metric(t("rp.k.storm", lang), fmt_date(storm["start"], lang))
        k3.metric(
            t("rp.k.lead", lang),
            "–"
            if lead is None
            else t(
                "rp.lead_before" if lead <= 0 else "rp.lead_after",
                lang,
                n=f"{abs(int(lead))} {t('bul.day' if abs(int(lead)) <= 1 else 'bul.days', lang)}",
            ),
        )
        dates = [e["date"] for e in days]
        default = alarm_day["date"] if alarm_day else dates[0]
        day = st.select_slider(
            t("rp.slider", lang), options=dates, value=default, format_func=lambda d: fmt_date(d, lang), key="replay_day"
        )
        e = next(x for x in days if x["date"] == day)
        left, right = st.columns([1, 1.3])
        with left:
            rg = e["regime"]
            exp = f'<span class="vg-exp">{t("experimental", lang)}</span>' if rg in EXPERIMENTAL else ""
            on = bool(e.get("alarm_on"))
            head = (
                t("dash.alarm_on", lang, date=fmt_date(e["alarm_since"], lang))
                if on and e.get("alarm_since")
                else t("dash.alarm_off", lang)
            )
            stamp = storm_replay.published_local(e)
            stamp_fmt = "%d/%m/%Y %H:%M" if lang == "fr" else "%Y-%m-%d %H:%M"
            sealed = t("rp.sealed_btc" if e.get("ots") == "bitcoin" else "rp.sealed", lang)
            st.markdown(
                f"""<div class="vg-card vg-today" style="--c:{colors.get(rg, MUTED)}">
                <p class="kicker">{t("rp.bulletin_of", lang, date=fmt_date(day, lang))}</p>
                <div class="wx"><span class="icon" aria-hidden="true">{WEATHER_ICON.get(rg, "")}</span>
                <div><div class="name">{t(f"weather.{rg}", lang)}{exp}</div><div class="reg">{reg(rg)}</div></div></div>
                <div class="vg-signal{" on" if on else ""}"><div class="head">{"● " if on else "✓ "}{head}</div>
                <div class="sub">{t("bul.p_stress", lang, p=fmt_pct(e.get("p_stress") or 0, lang))}</div></div>
                <p class="desc" style="font-size:.82rem">{
                    t("rp.published", lang, at=stamp.strftime(stamp_fmt) if stamp is not None else "–")
                } · {sealed}<br><code>sha256 {e["sha256"][:16]}…</code></p></div>""",
                unsafe_allow_html=True,
            )
            if on and rg != "stress":
                st.caption(t("rp.regime_vs_alarm", lang, weather=t(f"weather.{rg}", lang)))
            if day < storm["start"] and on:
                st.success(t("rp.ahead", lang, date=fmt_date(storm["start"], lang)))
                # US open of the storm's first day, in Paris time (15:30): was this bulletin out before it?
                open_paris = pd.Timestamp(f"{storm['start']} 09:30", tz="America/New_York").tz_convert("Europe/Paris")
                if stamp is not None and stamp < open_paris:
                    st.caption(t("rp.before_open", lang, at=stamp.strftime(stamp_fmt), open=open_paris.strftime(stamp_fmt)))
        with right:
            fig = go.Figure()
            xs = pd.to_datetime(dates)
            fig.add_trace(
                go.Scatter(
                    x=xs,
                    y=[x.get("p_stress") for x in days],
                    name=t("tr.lg.p", lang),
                    mode="lines+markers",
                    line=dict(color=colors["stress"], width=3),
                    hovertemplate="%{x|%d/%m}: %{y:.0%}<extra></extra>",
                )
            )
            if pipeline.provider.is_live and zone == "us":
                eq = pipeline.prices["equity"]
                dd = (eq / eq.rolling(252, min_periods=1).max() - 1).reindex(xs, method="ffill")
                fig.add_trace(
                    go.Scatter(
                        x=xs,
                        y=dd,
                        name=t("rp.drawdown", lang),
                        mode="lines",
                        line=dict(color=MUTED, width=2, dash="dot"),
                        hovertemplate="%{x|%d/%m}: %{y:.1%}<extra></extra>",
                    )
                )
            add_bands(
                fig,
                (
                    band(
                        pd.Timestamp(x["date"]) - pd.Timedelta(hours=12),
                        pd.Timestamp(x["date"]) + pd.Timedelta(hours=12),
                        "#d6453d",
                        0.10,
                    )
                    for x in days
                    if x.get("alarm_on")
                ),
            )
            fig.add_vline(x=pd.Timestamp(storm["start"]), line_color=colors["stress"], line_dash="dash")
            fig.add_annotation(
                xanchor="left",
                x=pd.Timestamp(storm["start"]),
                y=1.02,
                yref="paper",
                text=t("rp.storm_mark", lang),
                showarrow=False,
                font=dict(size=12),
            )
            fig.add_vline(x=pd.Timestamp(day), line_color=TEXT, line_width=1)
            fig.update_yaxes(tickformat=".0%")
            fig.update_xaxes(tickformat="%d/%m" if lang == "fr" else "%b %d", dtick=86400000 * 7)
            st.plotly_chart(base_layout(fig, 340), width="stretch", config=CHART_CONFIG)
            st.caption(t("rp.chart_help", lang))
        st.caption(t("rp.honest", lang))

# ================================================================ GLOBAL BOARD
with tab_board:
    # As published on each region's latest evening (publish/board.py): no data download, nothing recomputed.
    st.subheader(t("board.title", lang))
    st.caption(f"{t('board.intro', lang)} {t('board.app_help', lang)}")
    gb = global_board.board()
    cards = []
    for r in gb["regions"]:
        name = t(f"board.name.{r['region']}", lang)
        if r["date"] is None:
            cards.append(
                f'<div class="vg-card vg-region"><div class="r">{name}</div><div class="w">–</div>'
                f'<div class="p">{t("board.none", lang)}</div></div>'
            )
            continue
        if r.get("late"):
            st.warning(t("board.late", lang, region=name, date=fmt_date(r["date"], lang)))
        rg, change = r["regime"], r.get("p_stress_change")
        week = "" if change is None else f" · {t('board.pts', lang, v=fmt_num(change * 100, lang, 1))}"
        exp = f'<span class="vg-exp">{t("experimental", lang)}</span>' if rg in EXPERIMENTAL else ""
        alarm_html = (
            f'<div class="a on">● {t("bul.storm_since", lang, date=fmt_date(r["alarm_since"], lang))}</div>'
            if r.get("alarm_on") and r.get("alarm_since")
            else f'<div class="a">{t("bul.no_alarm", lang)}</div>'
        )
        cards.append(
            f'<div class="vg-card vg-region" style="--c:{colors.get(rg, MUTED)}">'
            f'<div class="r">{name} · {fmt_date(r["date"], lang)}</div>'
            f'<div class="w">{WEATHER_ICON.get(rg, "")} {t(f"weather.{rg}", lang)}{exp}</div>'
            f'<div class="p">{reg(rg)} · {t("tr.lg.p", lang)} {fmt_pct(r["p_stress"], lang)}{week}</div>{alarm_html}</div>'
        )
    st.markdown(f'<div class="vg-regions">{"".join(cards)}</div>', unsafe_allow_html=True)
    table = []
    for r in gb["regions"]:
        if r["date"] is None:
            continue
        since_key = "board.since_start" if r["regime_since_record_start"] else "board.since"
        table.append(
            {
                t("board.col.region", lang): t(f"board.name.{r['region']}", lang),
                t("tr.live.latest", lang): fmt_date(r["date"], lang),
                t("tr.col.regime", lang): f"{reg(r['regime'])} ({fmt_pct(r['p_regime'], lang)})"
                if r.get("p_regime") is not None
                else reg(r["regime"]),
                t("tr.lg.p", lang): fmt_pct(r["p_stress"], lang) if r.get("p_stress") is not None else "–",
                t("tr.lg.alarm", lang): t("tr.on", lang) if r.get("alarm_on") else t("tr.off", lang),
                t("board.col.since", lang): t(since_key, lang, date=fmt_date(r["regime_since"], lang), n=r["regime_days"]),
                t("board.col.record", lang): t("board.days", lang, n=r["days"])
                + (
                    f" · {t('tr.live.chain_ok', lang)}"
                    if r["chain_ok"]
                    else f" · {t('tr.live.chain_broken', lang, n=r['problems'])}"
                ),
            }
        )
    if table:
        st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch")
    st.caption(t("board.note", lang))

    st.subheader(t("board.ch.title", lang))
    card = global_board.read_scorecard(settings)
    if not card or not card.get("since"):
        st.info(t("board.ch.none", lang))
    else:
        st.caption(t("board.ch.since", lang, since=fmt_date(card["since"], lang), last=fmt_date(card["last_market_day"], lang)))
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        t("board.ch.model", lang): m["name"],
                        t("tr.col.days", lang): m["days"],
                        t("board.ch.chain", lang): "✓" if m["chain_ok"] else "✗",
                        t("board.ch.alarm_days", lang): m["alarm_days"],
                        t("board.ch.scored", lang): m["episodes_scored"],
                        t("board.ch.detected", lang): m["detected"],
                        t("tr.col.latency", lang): m["median_latency"],
                        t("board.ch.false", lang): m["false_alarms"],
                        t("board.ch.pending", lang): m["pending"] + m["false_alarms_pending"],
                    }
                    for m in card["models"].values()
                ]
            ),
            hide_index=True,
            width="stretch",
        )


# ================================================================ TRACK RECORD
def track_record_history(folder: Path, threshold: float) -> None:
    """What was published each evening since the first day: headline figures, the history chart and the journal of
    changes. Read from the published files only (publish/history.py): nothing is recomputed."""
    live = read_live(folder)
    if not live.entries:
        st.info(t("tr.app.empty", lang))
        return
    last = live.last
    spells, alarms = record_history.spells(live), record_history.alarm_spells(live)
    st.subheader(t("tr.app.title", lang, zone=t(f"region.{zone}", lang)))
    st.caption(t("tr.app.intro", lang, start=fmt_date(live.first, lang), end=fmt_date(last["date"], lang)))

    def wx(r):  # weather name always next to the regime name
        return f"{t(f'weather.{r}', lang)} ({reg(r)})" if r else "–"

    current = spells[-1] if spells else None
    stamped = sum(e["ots"] == "bitcoin" for e in live.entries)
    r = last.get("regime")
    if last.get("alarm_on"):
        alarm_v = f'<span style="color:#d6453d">{t("tr.on", lang)}</span>'
        alarm_s = t("tr.app.alarm_since", lang, date=fmt_date(last.get("alarm_since") or alarms[-1]["start"], lang))
    else:
        alarm_v, alarm_s = t("tr.off", lang), t("tr.app.alarm_count", lang, n=len(alarms))
    kpis = [
        (t("tr.live.days", lang), str(len(live.entries)), t("tr.live.since", lang, date=fmt_date(live.first, lang))),
        (
            t("tr.app.regime_now", lang),
            f"{WEATHER_ICON.get(r, '')} {t(f'weather.{r}', lang)}" if r else "–",
            t("tr.app.regime_since", lang, regime=reg(r), date=fmt_date(current["start"], lang), n=current["days"])
            if current
            else "",
        ),
        (t("tr.lg.alarm", lang), alarm_v, alarm_s),
        (
            t("tr.app.integrity", lang),
            t("tr.app.chain_ok", lang) if live.chain_ok else t("tr.app.chain_broken", lang, n=len(live.problems)),
            t("tr.app.ots", lang, n=stamped, total=len(live.entries)),
        ),
    ]
    st.markdown(
        '<div class="vg-kpis">'
        + "".join(
            f'<div class="vg-card vg-kpi"><div class="k">{k}</div><div class="v">{v}</div><div class="s">{sub}</div></div>'
            for k, v, sub in kpis
        )
        + "</div>",
        unsafe_allow_html=True,
    )
    if live.problems:
        st.error("  \n".join(live.problems))

    # The history: P(stress) as published each evening over the published regime, alarm days marked on top.
    days = [e for e in live.entries if e.get("alarm_on") is not None]
    dates = pd.to_datetime([e["date"] for e in days])
    fig = go.Figure()
    add_bands(
        fig,
        (
            band(
                pd.Timestamp(sp["start"]) - pd.Timedelta(hours=12),
                pd.Timestamp(sp["end"]) + pd.Timedelta(hours=12),
                colors[sp["regime"]],
                0.28 if dark else 0.16,
                layer="below",
            )
            for sp in spells
        ),
    )
    for r in regimes:  # legend entries for the regime bands that appear
        if any(sp["regime"] == r for sp in spells):
            fig.add_trace(
                go.Scatter(
                    x=[None],
                    y=[None],
                    mode="markers",
                    marker=dict(size=11, symbol="square", color=colors[r]),
                    name=wx(r),
                    showlegend=True,
                )
            )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=[e.get("p_stress") for e in days],
            mode="lines+markers",
            line=dict(color=theme.text, width=2),
            marker=dict(size=5),
            name=t("tr.lg.p", lang),
            customdata=[[wx(e.get("regime")), t("tr.on", lang) if e["alarm_on"] else t("tr.off", lang)] for e in days],
            hovertemplate="%{x|%d/%m/%Y}<br>%{customdata[0]}<br>P(stress) %{y:.0%}<br>"
            + t("tr.lg.alarm", lang)
            + " : %{customdata[1]}<extra></extra>",
        )
    )
    on = [d for d, e in zip(dates, days, strict=True) if e["alarm_on"]]
    if on:
        fig.add_trace(
            go.Scatter(
                x=on,
                y=[1.04] * len(on),
                mode="markers",
                marker=dict(symbol="square", size=7, color="#d6453d"),
                name=t("tr.app.alarm_days", lang),
                hoverinfo="skip",
            )
        )
    fig.add_hline(
        y=threshold,
        line=dict(color=MUTED, dash="dash", width=1),
        annotation_text=t("tr.app.threshold", lang, thr=fmt_pct(threshold, lang)),
        annotation_position="top left",
        annotation_font_color=MUTED,
    )
    base_layout(
        fig,
        360,
        yaxis=dict(range=[0, 1.08], tickformat=".0%"),
        xaxis=dict(type="date", tickformat="%d/%m"),
        hovermode="x unified",
    )
    fig.update_layout(legend=dict(y=-0.2))
    st.plotly_chart(fig, width="stretch", config=CHART_CONFIG)

    # The journal: every change between two published evenings, newest first.
    st.markdown(f"**{t('tr.app.journal', lang)}**")
    st.caption(t("tr.app.journal_help", lang))
    rows = []
    for ev in reversed(record_history.events(live)):
        what = t(
            f"tr.ev.{ev['kind']}",
            lang,
            before=wx(ev["before"]) if ev["kind"] != "version" else ev["before"] or "–",
            after=wx(ev["after"]) if ev["kind"] != "version" else ev["after"] or "–",
        )
        rows.append(
            {
                t("tr.col.date", lang): fmt_date(ev["date"], lang),
                t("tr.app.event", lang): what,
                t("tr.app.p_evening", lang): fmt_pct(ev["p_stress"], lang) if ev["p_stress"] is not None else "–",
            }
        )
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


with tab_track:
    folder = resolve(load_settings(region=zone)["publish"]["dir"])
    threshold = load_settings(region=zone)["validation"]["stress_probability_threshold"]
    if zone != "us" and not (folder / "index.csv").exists():
        st.info(t("region.no_record", lang))
    else:
        track_record_history(folder, threshold)
    if zone != "us" and (folder / "index.csv").exists():
        # A region that passed its rule (docs/REGIONS.md): its own hash-chained days, newest first.
        with st.expander(t("tr.app.all_days", lang)):
            st.caption(t("region.record", lang))
            st.dataframe(pd.read_csv(folder / "index.csv").iloc[::-1], hide_index=True, width="stretch")
    elif zone == "us":
        files = tuple(sorted((p.name, p.stat().st_mtime_ns) for p in folder.rglob("*.json*")))
        try:
            with st.spinner(t("app.loading", lang)):
                page = get_track_record_page(provider, lang, files, theme.name, load_mode)
        except Exception as exc:  # noqa: BLE001 - show the reason, keep the other tabs working
            st.error(f"{type(exc).__name__}: {exc}")
        else:
            components.html(page, height=2200, scrolling=True)
            st.download_button(
                t("tr.app.download", lang),
                get_track_record_page(provider, lang, files, theme.name, load_mode, full=True),
                f"track-record-{lang}.html",
                "text/html",
            )

# ================================================================ ALERTS
if "alerts" in tabs:
    with tabs["alerts"]:
        alerts = pipeline.alerts(model)
        alerts = alerts[alerts["date"] <= as_of]
        st.subheader(t("alerts.rules", lang))
        a = settings["alerts"]
        st.markdown(
            "\n".join(
                [
                    f"- {t('alerts.rule.regime_change', lang, days=settings['validation']['confirm_days'])}",
                    f"- {t('alerts.rule.stress_probability', lang, value=fmt_pct(threshold, lang))}",
                    f"- {t('alerts.rule.early_warning', lang, value=fmt_pct(a['early_warning_probability'], lang))}",
                    f"- {t('alerts.rule.score_jump', lang, value=fmt_num(a['score_jump'], lang).lstrip('+'))}",
                ]
            )
        )
        if a.get("enabled", False):
            st.caption(t("alerts.channels", lang, channels=", ".join(a.get("channels") or []) or "-"))
            from pfe_drai import notify

            st.markdown(f"**{t('alerts.preview', lang)}**")
            message = notify.preview(resolve(settings["publish"]["dir"]), settings, lang)
            if message is None:
                st.caption(t("alerts.preview.none", lang))
            else:
                st.text(f"{message[0]}\n\n{message[1]}")

        st.subheader(t("alerts.title", lang))
        types = ["regime_change", "stress_probability", "early_warning", "score_jump"]
        c1, c2 = st.columns([2, 1])
        chosen = c1.multiselect(t("alerts.filter", lang), types, default=types, format_func=lambda x: t(f"alert.type.{x}", lang))
        years = c2.slider(t("alerts.period", lang), 1, 25, 3, format="%d " + ("ans" if lang == "fr" else "years"))
        view = alerts[alerts["type"].isin(chosen) & (alerts["date"] >= as_of - pd.DateOffset(years=years))]

        def message(row) -> str:
            if row["type"] == "regime_change":
                return t("alert.msg.regime_change", lang, old=reg(row["old"]), new=reg(row["new"]))
            if row["type"] == "score_jump":
                return t(
                    "alert.msg.score_jump", lang, dimension=t(f"dimension.{row['old']}", lang), value=fmt_num(row["value"], lang)
                )
            return t(f"alert.msg.{row['type']}", lang, value=fmt_pct(row["value"], lang))

        if view.empty:
            st.info(t("alerts.none", lang))
        else:
            st.dataframe(
                pd.DataFrame(
                    {
                        t("alerts.date", lang): view["date"].map(lambda d: fmt_date(d, lang)),
                        t("alerts.type", lang): view["type"].map(lambda x: t(f"alert.type.{x}", lang)),
                        t("alerts.severity", lang): view["severity"].map(lambda x: t(f"alert.severity.{x}", lang)),
                        t("alerts.message", lang): view.apply(message, axis=1),
                    }
                ),
                hide_index=True,
                width="stretch",
            )

# ================================================================ SCENARIOS & COMMITTEE
with tab_scen:
    assets, scenarios = load_library(settings)
    funds = load_funds(settings)
    portfolio = None  # your own portfolio: read in memory on each run, never written or cached
    c1, c2 = st.columns([1, 1])
    with c1:
        source = (
            st.segmented_control(
                t("portfolio.source", lang),
                ["model", "own"],
                default="model",
                format_func=lambda x: t(f"portfolio.source.{x}", lang),
                key="portfolio_source",
            )
            or "model"
        )
        if source == "model":
            fund_id = st.selectbox(
                t("app.fund", lang),
                [f.id for f in funds],
                index=1,
                format_func=lambda i: next(f.name[lang] for f in funds if f.id == i),
            )
            base = next(f for f in funds if f.id == fund_id)
            with st.expander(t("app.edit_weights", lang)):
                edited = st.data_editor(
                    pd.DataFrame(
                        {
                            "asset": [t(f"asset.{a}", lang) for a in assets],
                            "weight": [base.weights.get(a, 0.0) * 100 for a in assets],
                        }
                    ),
                    hide_index=True,
                    disabled=["asset"],
                    width="stretch",
                    key=f"weights-{fund_id}",
                    column_config={
                        "asset": st.column_config.TextColumn(t("scen.by_asset", lang)),
                        "weight": st.column_config.NumberColumn("%", min_value=0.0, max_value=100.0, step=1.0),
                    },
                )
                total = edited["weight"].sum()
                st.caption(t("app.weights_sum", lang, value=f"{total:.0f} %"))
            weights = {a: w / 100 for a, w in zip(assets, edited["weight"], strict=True)}
            fund = Fund(id=f"{fund_id}", name=base.name, weights=weights)
        else:
            fund = None
            st.caption(t("portfolio.help", lang))
            pasted = st.text_area(
                t("portfolio.paste", lang), height=170, key="portfolio_text", placeholder=portfolio_template(assets, lang)
            )
            uploaded = st.file_uploader(t("portfolio.upload", lang), type=["csv", "txt"], key="portfolio_file")
            raw = uploaded.getvalue() if uploaded is not None else pasted
            if raw and raw.strip():
                try:
                    portfolio = parse_portfolio(raw, assets)
                    fund = portfolio.fund()
                    for line in portfolio_messages(portfolio.warnings, lang):
                        st.warning(line)
                except PortfolioError as err:
                    st.error(
                        t("portfolio.invalid", lang) + "\n\n" + "\n".join(f"- {m}" for m in portfolio_messages(err.errors, lang))
                    )
            st.download_button(
                t("portfolio.template", lang),
                portfolio_template(assets, lang),
                f"portfolio-template-{lang}.csv",
                "text/csv",
            )
            st.caption(t("portfolio.classes", lang, values=", ".join(f"{a} ({t(f'asset.{a}', lang)})" for a in assets)))
            st.caption(f"🔒 {t('portfolio.memory', lang)}")
    with c2:
        top_k = st.slider(t("scen.selected", lang), 1, len(scenarios), settings["scenarios"]["top_k"])
        aum_m = st.number_input(t("scen.aum", lang), min_value=0.0, value=50.0, step=5.0, help=t("scen.aum_help", lang))
        aum = aum_m * 1e6 if aum_m > 0 else None
        if portfolio is not None:
            st.caption(
                t("portfolio.read", lang, n=len(portfolio.holdings), k=sum(1 for w in portfolio.weights.values() if w > 0))
            )
            st.dataframe(
                pd.DataFrame(
                    {
                        t("portfolio.col.holding", lang): [h.name for h in portfolio.holdings],
                        t("portfolio.col.class", lang): [t(f"asset.{h.asset}", lang) for h in portfolio.holdings],
                        t("portfolio.col.weight", lang): [fmt_pct(h.weight, lang, 1) for h in portfolio.holdings],
                    }
                ),
                hide_index=True,
                width="stretch",
                height=min(38 + 35 * len(portfolio.holdings), 300),
            )

    if fund is None:
        st.info(t("portfolio.waiting", lang))
    else:
        st.subheader(t("scen.title", lang))
        st.caption(t("scen.help", lang))
        ranking = rank_scenarios(scenarios, pd.Series(state.scores), pd.Series(state.probabilities))
        impacts = impact_table(fund, scenarios, list(ranking["id"])).set_index("id")
        by_id = {s.id: s for s in scenarios}
        ranking["name"] = ranking["id"].map(lambda i: by_id[i].name[lang])
        # Three figures a committee reads first: the closest past crisis, and the worst and average loss of those kept.
        kept = impacts.loc[list(ranking["id"].head(top_k)), "total"]
        worst_id = kept.idxmin()

        def _money(v):
            return f" · {fmt_eur(v * aum, lang)}" if aum else ""

        st.markdown(
            '<div class="vg-kpis">'
            f'<div class="vg-card vg-kpi"><div class="k">{t("scen.kpi.closest", lang)}</div>'
            f'<div class="v" style="font-size:1.15rem">{by_id[ranking["id"].iloc[0]].name[lang]}</div>'
            f'<div class="s">{t("scen.col.relevance", lang)} {fmt_pct(ranking["relevance"].iloc[0], lang)}</div></div>'
            f'<div class="vg-card vg-kpi"><div class="k">{t("scen.kpi.worst", lang, n=top_k)}</div>'
            f'<div class="v">{fmt_pct(kept.min(), lang, 1)}</div>'
            f'<div class="s">{by_id[worst_id].name[lang]}{_money(kept.min())}</div></div>'
            f'<div class="vg-card vg-kpi"><div class="k">{t("scen.kpi.mean", lang, n=top_k)}</div>'
            f'<div class="v">{fmt_pct(kept.mean(), lang, 1)}</div><div class="s">{_money(kept.mean()).lstrip(" ·")}</div></div>'
            "</div>",
            unsafe_allow_html=True,
        )
        # Where today sits next to each past crisis of the library: the selection the committee is shown is not a
        # fixed list, it is the top_k crises closest to today's (stress, growth, inflation) position.
        dims = ["stress", "growth", "inflation"]
        today = {d: float(state.scores[d]) for d in dims}
        kept_ids = set(ranking["id"].head(top_k))
        st.subheader(t("scen.near.title", lang))
        st.markdown(
            t(
                "scen.near.today",
                lang,
                date=fmt_date(state.date, lang),
                stress=fmt_num(today["stress"], lang),
                growth=fmt_num(today["growth"], lang),
                inflation=fmt_num(today["inflation"], lang),
                k=top_k,
                n=len(scenarios),
                names=", ".join(by_id[i].name[lang] for i in ranking["id"].head(top_k)),
            )
        )
        # How stable the selection is: the crises kept one week and one month earlier.
        moves = []
        for h in selection_history(scenarios, pipeline.scores, probs, state.date, top_k):
            when = t(f"scen.near.lag.{h['lag']}", lang)
            if not h["entered"] and not h["left"]:
                moves.append(t("scen.near.same", lang, when=when))
            else:
                moves.append(
                    t(
                        "scen.near.changed",
                        lang,
                        when=when,
                        date=fmt_date(h["date"], lang),
                        entered=", ".join(by_id[i].name[lang] for i in h["entered"]) or "–",
                        left=", ".join(by_id[i].name[lang] for i in h["left"]) or "–",
                    )
                )
        if moves:
            st.caption(" ".join(moves))

        # One card per crisis kept: today next to the crisis on each dimension, what they share and where they differ.
        measured = measured_profiles(pipeline.scores, scenarios)
        st.caption(t("scen.card.legend", lang))
        top = ranking.head(top_k).reset_index(drop=True)
        for start in range(0, len(top), 3):
            cols = st.columns(3)
            for col, (_, row) in zip(cols, top.iloc[start : start + 3].iterrows(), strict=False):
                sc = by_id[row["id"]]
                gaps = {d: row[f"profile_{d}"] - today[d] for d in dims}
                common = min(gaps, key=lambda d: abs(gaps[d]))
                apart = max(gaps, key=lambda d: abs(gaps[d]))
                dim_lower = lambda d: t(f"dimension.{d}", lang).lower()  # noqa: E731
                with col, st.container(border=True):
                    total = impacts.loc[row["id"], "total"]
                    st.markdown(
                        f"**{int(row.name) + 1}. {sc.name[lang]}**  \n"
                        f"<span style='color:{MUTED};font-size:0.85rem'>{fmt_date(sc.start, lang)} – {fmt_date(sc.end, lang)} · "
                        f"{reg(sc.regime)} · {t('scen.col.relevance', lang)} {fmt_pct(row['relevance'], lang)}</span>",
                        unsafe_allow_html=True,
                    )
                    card = go.Figure()
                    labels = [t(f"dimension.{d}", lang) for d in dims]
                    card.add_trace(
                        go.Bar(
                            y=labels,
                            x=[today[d] for d in dims],
                            orientation="h",
                            name=t("scen.near.today_point", lang),
                            marker_color=MUTED,
                            hovertemplate="%{y}: %{x:.2f}<extra></extra>",
                        )
                    )
                    card.add_trace(
                        go.Bar(
                            y=labels,
                            x=[row[f"profile_{d}"] for d in dims],
                            orientation="h",
                            name=t("scen.card.profile", lang),
                            marker_color=colors[sc.regime],
                            hovertemplate="%{y}: %{x:.2f}<extra></extra>",
                        )
                    )
                    if measured.get(sc.id):
                        card.add_trace(
                            go.Scatter(
                                y=labels,
                                x=[measured[sc.id][d] for d in dims],
                                mode="markers",
                                name=t("scen.card.measured", lang),
                                marker=dict(symbol="diamond", size=10, color=TEXT),
                                hovertemplate="%{y}: %{x:.2f}<extra></extra>",
                            )
                        )
                    card.add_vline(x=0, line_color=MUTED, line_width=1)
                    base_layout(card, 150, barmode="group", bargap=0.25, showlegend=False)
                    card.update_layout(margin=dict(l=10, r=10, t=5, b=5))
                    card.update_yaxes(autorange="reversed")
                    st.plotly_chart(card, width="stretch", config=CHART_CONFIG, key=f"near_card_{sc.id}")
                    st.markdown(
                        t(
                            "scen.card.why",
                            lang,
                            common=dim_lower(common),
                            common_gap=fmt_num(abs(gaps[common]), lang).lstrip("+"),
                            apart=dim_lower(apart),
                            apart_gap=fmt_num(gaps[apart], lang),
                        )
                        + "  \n"
                        + t("scen.card.impact", lang, value=fmt_pct(total, lang, 1))
                        + (f" · {fmt_eur(total * aum, lang)}" if aum else "")
                    )

        short = {sc.id: sc.start[:4] for sc in scenarios}
        near = make_subplots(
            rows=1,
            cols=2,
            horizontal_spacing=0.09,
            subplot_titles=(
                f"{t('dimension.stress', lang)} × {t('dimension.growth', lang)}",
                f"{t('dimension.stress', lang)} × {t('dimension.inflation', lang)}",
            ),
        )
        for col, other in ((1, "growth"), (2, "inflation")):
            for _, row in ranking.iterrows():
                if row["id"] in kept_ids:  # dotted line from today to each crisis kept
                    near.add_trace(
                        go.Scatter(
                            x=[today["stress"], row["profile_stress"]],
                            y=[today[other], row[f"profile_{other}"]],
                            mode="lines",
                            line=dict(color=MUTED, width=1, dash="dot"),
                            hoverinfo="skip",
                            showlegend=False,
                        ),
                        row=1,
                        col=col,
                    )
            for regime in settings["regimes"]["order"]:
                sub = ranking[ranking["regime"] == regime]
                if sub.empty:
                    continue
                kept_mask = sub["id"].isin(kept_ids)
                near.add_trace(
                    go.Scatter(
                        x=sub["profile_stress"],
                        y=sub[f"profile_{other}"],
                        mode="markers+text",
                        name=reg(regime),
                        legendgroup=regime,
                        showlegend=col == 1,
                        marker=dict(
                            color=colors[regime],
                            size=[16 if k else 10 for k in kept_mask],
                            opacity=[1.0 if k else 0.45 for k in kept_mask],
                            line=dict(color=TEXT, width=[1.5 if k else 0 for k in kept_mask]),
                        ),
                        text=[short[i] for i in sub["id"]],
                        textposition="top center",
                        textfont=dict(color=TEXT, size=11),
                        customdata=[
                            [by_id[i].name[lang], fmt_num(d, lang).lstrip("+"), fmt_pct(r, lang)]
                            for i, d, r in zip(sub["id"], sub["distance"], sub["relevance"], strict=True)
                        ],
                        hovertemplate="%{customdata[0]}<br>"
                        + t("scen.col.distance", lang)
                        + " %{customdata[1]} · "
                        + t("scen.col.relevance", lang)
                        + " %{customdata[2]}<extra></extra>",
                    ),
                    row=1,
                    col=col,
                )
            near.add_trace(
                go.Scatter(
                    x=[today["stress"]],
                    y=[today[other]],
                    mode="markers+text",
                    name=t("scen.near.today_point", lang),
                    showlegend=col == 1,
                    marker=dict(symbol="star", size=20, color=TEXT),
                    text=[t("scen.near.today_point", lang)],
                    textposition="bottom center",
                    textfont=dict(color=TEXT, size=12),
                    hovertemplate=t("scen.near.today_point", lang) + " (%{x:.2f} ; %{y:.2f})<extra></extra>",
                ),
                row=1,
                col=col,
            )
            near.update_xaxes(title_text=t("dimension.stress", lang), row=1, col=col)
            near.update_yaxes(title_text=t(f"dimension.{other}", lang), row=1, col=col)
        base_layout(near, 430)
        near.update_layout(legend=dict(y=-0.22))
        near.update_annotations(font=dict(color=TEXT, size=13))
        st.plotly_chart(near, width="stretch", config=CHART_CONFIG)
        st.caption(t("scen.near.method", lang))

        st.dataframe(
            pd.DataFrame(
                {
                    t("scen.col.rank", lang): range(1, len(ranking) + 1),
                    t("scen.col.kept", lang): ranking["id"].map(lambda i: "✓" if i in kept_ids else ""),
                    t("scen.col.scenario", lang): ranking["name"],
                    t("scen.col.regime", lang): ranking["regime"].map(reg),
                    **{t(f"dimension.{d}", lang): ranking[f"profile_{d}"].map(lambda v: fmt_num(v, lang)) for d in dims},
                    t("scen.col.distance", lang): ranking["distance"].map(lambda v: fmt_num(v, lang).lstrip("+")),
                    t("scen.col.regime_prob", lang): ranking["regime_probability"].map(lambda v: fmt_pct(v, lang)),
                    t("scen.col.relevance", lang): ranking["relevance"] * 100,
                    t("portfolio.col.impact" if portfolio else "scen.col.impact", lang): ranking["id"].map(
                        lambda i: fmt_pct(impacts.loc[i, "total"], lang, 1)
                    ),
                    **(
                        {
                            t("scen.col.impact_eur", lang): ranking["id"].map(
                                lambda i: fmt_eur(impacts.loc[i, "total"] * aum, lang)
                            )
                        }
                        if aum
                        else {}
                    ),
                }
            ),
            hide_index=True,
            width="stretch",
            column_config={
                t("scen.col.relevance", lang): st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f %%")
            },
        )

        # Are the library profiles where the model actually stood during each crisis? (data permitting)
        with st.expander(t("scen.check.title", lang)):
            rows = []
            for sc in scenarios:
                m = measured.get(sc.id)
                rows.append(
                    {
                        t("scen.col.scenario", lang): sc.name[lang],
                        **{
                            f"{t(f'dimension.{d}', lang)} · {t('scen.check.library', lang)}": fmt_num(v, lang)
                            for d, v in zip(dims, sc.profile, strict=True)
                        },
                        **{
                            f"{t(f'dimension.{d}', lang)} · {t('scen.check.measured', lang)}": (fmt_num(m[d], lang) if m else "–")
                            for d in dims
                        },
                        t("scen.check.days", lang): m["days"] if m else 0,
                    }
                )
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            st.caption(t("scen.check.help", lang))

        # The same question asked of the data: the past days that looked most like today, and what followed them.
        found = analogue_days(
            pipeline.scores,
            pipeline.prices["equity"],
            pipeline.episodes,
            state.date,
            scenarios,
            regimes=probs.idxmax(axis=1),
        )
        if not found.table.empty:
            sm = found.summary
            st.subheader(t("scen.analog.title", lang))
            st.markdown(
                t(
                    "scen.analog.summary",
                    lang,
                    n=sm["n"],
                    first=fmt_date(sm["first"], lang),
                    count=sm["episode_count"],
                    share=fmt_pct(sm["episode_share"], lang),
                    base=fmt_pct(sm["base_episode_share"], lang),
                    median=fmt_pct(sm["median_drawdown"], lang, 1),
                    base_median=fmt_pct(sm["base_median_drawdown"], lang, 1),
                    worst=fmt_pct(sm["worst_drawdown"], lang, 1),
                )
            )
            tab = found.table
            st.dataframe(
                pd.DataFrame(
                    {
                        t("scen.analog.date", lang): tab["date"].map(lambda d: fmt_date(d, lang)),
                        t("scen.col.regime", lang): tab["regime"].map(lambda r: reg(r) if r in colors else "–"),
                        **{t(f"dimension.{d}", lang): tab[d].map(lambda v: fmt_num(v, lang)) for d in dims},
                        t("scen.col.distance", lang): tab["distance"].map(lambda v: fmt_num(v, lang).lstrip("+")),
                        t("scen.analog.drawdown", lang): tab["worst_drawdown"].map(lambda v: fmt_pct(v, lang, 1)),
                        t("scen.analog.episode", lang): tab["episode_follows"].map(lambda v: "✓" if v else ""),
                        t("scen.analog.crisis", lang): tab["crisis"].map(lambda i: by_id[i].name[lang] if i in by_id else "–"),
                    }
                ),
                hide_index=True,
                width="stretch",
            )
            st.caption(t("scen.analog.help", lang))

        st.subheader(t("portfolio.impact_title" if portfolio else "scen.impact_title", lang))
        chosen_ids = list(ranking["id"].head(top_k))
        sel = impacts.loc[chosen_ids]
        fig = go.Figure(
            go.Bar(
                x=[by_id[i].name[lang] for i in chosen_ids],
                y=sel["total"],
                marker_color=[colors[by_id[i].regime] for i in chosen_ids],
                text=[fmt_pct(v, lang, 1) + (f"<br>{fmt_eur(v * aum, lang)}" if aum else "") for v in sel["total"]],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{x}: %{y:.1%}<extra></extra>",
            )
        )
        fig.update_yaxes(tickformat=".0%")
        fig.add_hline(y=0, line_color=MUTED, line_width=1)
        st.plotly_chart(base_layout(fig, 320, showlegend=False), width="stretch", config=CHART_CONFIG)
        with st.expander(t("scen.by_asset", lang)):
            contrib = sel[assets].T
            contrib.index = [t(f"asset.{a}", lang) for a in assets]
            contrib.columns = [by_id[i].name[lang] for i in chosen_ids]
            st.dataframe(contrib.map(lambda v: fmt_pct(v, lang, 2)), width="stretch")
        if portfolio is not None:
            with st.expander(t("portfolio.by_holding", lang)):
                per_holding = holdings_impact(portfolio, scenarios, chosen_ids)
                per_holding.columns = [by_id[i].name[lang] for i in chosen_ids]
                st.dataframe(per_holding.map(lambda v: fmt_pct(v, lang, 2)), width="stretch")
                st.caption(t("portfolio.mapping", lang))
        st.caption(t("scen.indicative", lang))

        # The full committee pack: the note plus contributions, live track record, other markets and decisions table.
        st.subheader(t("pack.button", lang))
        st.caption(t("pack.button.help", lang))

        # The PDF and HTML files are built only when their button is clicked, not on every click elsewhere in the app.
        def pack():
            return build_pack(pipeline, lang, model, fund=fund, date=as_of, top_k=top_k, aum=aum)

        stamp = state.date.date().isoformat()
        p1, p2 = st.columns(2)
        p1.download_button(
            t("pack.download_pdf", lang),
            lambda: to_pack_pdf(pack()),
            f"dossier-comite-{stamp}-{lang}.pdf",
            "application/pdf",
            type="primary",
            width="stretch",
            key="pack_pdf",
        )
        p2.download_button(
            t("pack.download_html", lang),
            lambda: to_pack_html(pack()),
            f"dossier-comite-{stamp}-{lang}.html",
            "text/html",
            width="stretch",
            key="pack_html",
        )

        st.subheader(t("scen.note", lang))
        st.caption(t("scen.note_help", lang))
        note = build_note(pipeline, lang, model, fund=fund, date=as_of, top_k=top_k, aum=aum)  # the pack's own note
        markdown = to_markdown(note)
        d1, d2, d3 = st.columns(3)
        d1.download_button(
            f"{t('app.download', lang)} PDF", lambda: to_pdf(note), f"note-{stamp}-{lang}.pdf", "application/pdf", width="stretch"
        )
        d2.download_button(
            f"{t('app.download', lang)} HTML", to_html(note), f"note-{stamp}-{lang}.html", "text/html", width="stretch"
        )
        d3.download_button(
            f"{t('app.download', lang)} Markdown", markdown, f"note-{stamp}-{lang}.md", "text/markdown", width="stretch"
        )
        # The note as it will be printed: its own HTML page, framed like a sheet of paper.
        components.html(to_html(note), height=820, scrolling=True)
