import datetime as dt
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"


def test_world_date_outside_the_data_is_clamped():
    # A map date kept from an earlier run (e.g. today, before the source's last close) must not crash the app.
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.session_state["world_date"] = dt.date(2099, 1, 1)
    at.run()
    assert not at.exception
    assert at.session_state["world_date"] < dt.date(2099, 1, 1)


def test_world_local_currency_and_link_views():
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    at.sidebar.radio[0].set_value("English").run()
    assert not at.exception

    def control(label):
        return next(c for c in at.segmented_control if c.label == label)

    control("View").set_value("returns").run()
    control("Currency").set_value("local").run()
    assert not at.exception
    assert any("H.10" in c.value for c in at.caption)  # the FX note and its caveat are shown
    control("View").set_value("link").run()
    assert not at.exception
    control("Colour by").set_value("beta").run()
    control("Window").set_value(63).run()
    assert not at.exception
    assert any("not a cause" in c.value for c in at.caption)


def test_dark_mode_switch_restyles_the_charts_and_both_languages_have_the_label():
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    toggle = next(c for c in at.sidebar.toggle if c.key == "dark_mode")
    assert toggle.value is False
    toggle.set_value(True).run()
    assert not at.exception
    assert at.session_state["dark_mode"] is True
    assert any("background:#0d0d0d" in m.value for m in at.markdown)  # the dark page CSS is injected
    toggle.set_value(False).run()
    assert not at.exception
    assert not any("background:#0d0d0d" in m.value for m in at.markdown)


def test_dashboard_explains_the_regime_in_both_languages():
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    assert not at.exception
    assert any(h.value == "Pourquoi ce régime" for h in at.subheader)
    assert any(m.value.startswith("La règle donne") for m in at.markdown)
    at.sidebar.radio[0].set_value("English").run()
    assert not at.exception
    assert {"Why this regime", "What would flip the rule", "What drives the stress alarm"} <= {h.value for h in at.subheader}
    assert any("not a cause" in c.value or "does not identify a cause" in c.value for c in at.caption)


def test_global_board_tab_reads_the_published_record():
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    assert not at.exception
    assert {"Vue mondiale", "Tableau des challengers"} <= {h.value for h in at.subheader}
    cards = next(m.value for m in at.markdown if 'class="vg-regions"' in m.value)  # one weather card per region
    assert "États-Unis" in cards and "vg-region" in cards


def test_dashboard_shows_the_outlook_from_history_with_its_caveat():
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    at.sidebar.radio[0].set_value("English").run()
    assert not at.exception
    assert any(h.value == "Historical regime durations and transitions" for h in at.subheader)
    assert any("not a forecast and not advice" in c.value for c in at.caption)


def test_scenarios_with_your_own_portfolio_in_memory():
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    at.sidebar.radio[0].set_value("English").run()
    source = next(c for c in at.segmented_control if c.key == "portfolio_source")
    source.set_value("own").run()
    assert not at.exception
    assert any("Paste or upload your weights" in i.value for i in at.info)
    assert any("nothing is saved on disk" in c.value for c in at.caption)
    box = next(a for a in at.text_area if a.key == "portfolio_text")
    box.input("asset,weight\nbitcoin,100\n").run()
    assert not at.exception
    assert any('unknown asset class "bitcoin"' in e.value for e in at.error)
    box.input("holding,asset_class,weight\nMSCI World ETF,equity_world,60\nBund,gov_bonds,40\n").run()
    assert not at.exception
    assert not at.error
    assert any(h.value == "Impact of the selected scenarios on your portfolio" for h in at.subheader)
    assert any("2 holdings read" in c.value for c in at.caption)


def test_single_stock_on_simulated_data_says_it_needs_real_prices():
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    at.sidebar.radio[0].set_value("English").run()
    next(c for c in at.segmented_control if c.key == "portfolio_source").set_value("own").run()
    next(a for a in at.text_area if a.key == "portfolio_text").input(
        "holding,asset_class,ticker,weight\nApple,stock,AAPL,20\nWorld,equity_world,,80\n"
    ).run()
    assert not at.exception
    assert any("Single stocks require market prices" in e.value for e in at.error)
    assert any("Apple" in str(df.value) for df in at.dataframe)  # the holdings read are still shown


def test_single_stock_impact_with_prices(monkeypatch):
    # Real prices need Tiingo: stand in a price feed (SPY-like for 1993 on, a young stock from 2015).
    import numpy as np
    import pandas as pd

    import pfe_drai.scenarios.stocks as stocks

    idx = pd.bdate_range("1993-01-29", "2026-10-02")
    spy = pd.Series(100 * np.cumprod(1 + np.random.default_rng(3).normal(0.0003, 0.01, len(idx))), index=idx)
    feed = {"SPY": spy, "OLDCO": spy * 2, "NEWCO": spy.loc["2015":] * 3}
    monkeypatch.setattr(stocks, "tiingo_fetcher", lambda settings: lambda tk: feed[tk])
    fx = pd.Series(1.0 + 0.1 * np.sin(np.arange(len(idx)) / 300), index=idx)  # US dollars per euro
    monkeypatch.setattr(stocks, "eurusd", lambda settings: fx)

    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    at.sidebar.radio[0].set_value("English").run()
    next(c for c in at.segmented_control if c.key == "portfolio_source").set_value("own").run()
    next(a for a in at.text_area if a.key == "portfolio_text").input(
        "holding,asset_class,ticker,weight\nOld Co,stock,OLDCO,20\nNew Co,stock,NEWCO,20\nWorld,equity_world,,60\n"
    ).run()
    assert not at.exception
    assert not at.error
    assert any(h.value == "Impact of the selected scenarios on your portfolio" for h in at.subheader)
    assert any("beta-implied return" in c.value for c in at.caption)
    assert any("NEWCO" in str(df.value) for df in at.dataframe)
    assert any("USD →" in str(df.value.to_string()) for df in at.dataframe)  # the currency effect is shown


def test_committee_view_by_default_and_expert_mode_shows_the_knobs():
    """Default: published settings, the committee's tabs; expert mode: data source, model, threshold, every tab."""
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    assert not at.exception
    assert any('class="vg-brand"' in m.value and "Vigie" in m.value for m in at.markdown)
    assert [s.label for s in at.sidebar.slider] == []  # no alarm-threshold knob for committee users
    assert len(at.tabs) == 7
    at.session_state["expert_mode"] = True
    at.run()
    assert not at.exception
    assert len(at.tabs) == 10
    assert any(s.label.startswith("Seuil") for s in at.sidebar.slider)


def test_scenario_impacts_in_euros():
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    aum = next(n for n in at.number_input if n.label.startswith("Encours"))
    aum.set_value(100.0).run()
    assert not at.exception
    assert any("M€" in str(df.value.to_string()) for df in at.dataframe)
    assert any(h.value == "Dossier de comité complet" for h in at.subheader)  # the full pack, next to the note
    assert len(at.get("download_button")) >= 5  # note PDF/HTML/Markdown + pack PDF/HTML


def test_public_deployment_hides_raw_market_data_and_expert_mode(monkeypatch):
    monkeypatch.setenv("PFE_DRAI_PUBLIC", "1")
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    assert not at.exception
    labels = [tab.label for tab in at.tabs]
    assert "Marchés mondiaux" not in labels and len(labels) == 6
    assert not any(tg.label == "Mode expert" for tg in at.sidebar.toggle)


def test_public_deployment_refuses_single_stocks(monkeypatch):
    monkeypatch.setenv("PFE_DRAI_PUBLIC", "1")
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    at.sidebar.radio[0].set_value("English").run()
    next(c for c in at.segmented_control if c.key == "portfolio_source").set_value("own").run()
    next(a for a in at.text_area if a.key == "portfolio_text").input("Apple,stock,AAPL,20\nWorld,equity_world,,80\n").run()
    assert not at.exception
    assert any("not available in the public deployment" in e.value for e in at.error)


def test_storm_replay_tab_shows_the_published_bulletins():
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    assert not at.exception
    assert any(h.value.startswith("Rejeu d'un épisode de stress") for h in at.subheader)
    slider = next(s for s in at.select_slider if s.key == "replay_day")
    assert slider.value == "2026-11-19"  # opens on the first alarm day of the published record
    slider.set_value("2026-11-24").run()
    assert not at.exception


def test_app_says_where_the_data_comes_from_and_opens_offline(monkeypatch, tmp_path):
    """Fast start (docs/FAST_START.md): first start downloads and saves, the next one reuses it, offline reads it."""
    import streamlit as st

    from pfe_drai.data import snapshot as snapshots

    st.cache_resource.clear()  # pipelines cached by earlier tests in this process did not go through the snapshot
    st.cache_data.clear()
    monkeypatch.setattr(snapshots, "NETWORK", ("synthetic",))  # simulated data standing in for a network source
    monkeypatch.setattr(snapshots, "path", lambda settings: tmp_path / f"{snapshots.key(settings)}.pkl")
    at = AppTest.from_file(str(APP), default_timeout=900)
    at.run()
    assert not at.exception
    assert any(c.value.startswith("Données téléchargées le") for c in at.sidebar.caption)
    assert any(b.label == "Retélécharger les données" for b in at.sidebar.button)
    again = AppTest.from_file(str(APP), default_timeout=900)
    again.run()  # the pipeline is cached in this process: still today's copy, no download
    assert not again.exception
    monkeypatch.setenv("PFE_DRAI_OFFLINE", "1")
    offline = AppTest.from_file(str(APP), default_timeout=900)
    offline.run()
    assert not offline.exception
    assert any(i.value.startswith("Mode hors ligne : données enregistrées le") for i in offline.sidebar.info)
    assert not any(b.label == "Retélécharger les données" for b in offline.sidebar.button)
    st.cache_resource.clear()  # leave no pipeline read from the temporary copy to the next tests
    st.cache_data.clear()
