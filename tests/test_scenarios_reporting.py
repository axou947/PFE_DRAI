import hashlib
import json

import pandas as pd
import pytest

from pfe_drai.publish import NotLiveDataError, publish
from pfe_drai.reporting import build_note, to_html, to_markdown, to_pdf
from pfe_drai.scenarios import fund_impact, load_funds, load_library, rank_scenarios
from pfe_drai.validation import rule_fingerprint


def test_fund_weights_sum_to_one(settings):
    for fund in load_funds(settings):
        assert abs(sum(fund.weights.values()) - 1) < 1e-9, fund.id


def test_scenarios_cover_asset_classes(settings):
    assets, scenarios = load_library(settings)
    for sc in scenarios:
        assert set(sc.shocks) == set(assets), sc.id
        assert sc.regime in settings["regimes"]["order"]


def test_stress_state_ranks_crises_first(settings):
    _, scenarios = load_library(settings)
    scores = pd.Series({"stress": 3.0, "growth": -2.0, "inflation": -0.8})
    probs = pd.Series({"expansion": 0.0, "overheating": 0.0, "slowdown": 0.1, "stress": 0.9})
    ranking = rank_scenarios(scenarios, scores, probs)
    assert ranking.iloc[0]["regime"] == "stress"


def test_ranking_keeps_each_crisis_profile_and_its_distance(settings):
    _, scenarios = load_library(settings)
    scores = pd.Series({"stress": 3.0, "growth": -2.0, "inflation": -0.8})
    probs = pd.Series({"expansion": 0.0, "overheating": 0.0, "slowdown": 0.1, "stress": 0.9})
    ranking = rank_scenarios(scenarios, scores, probs).set_index("id")
    gfc = ranking.loc["gfc_2008"]  # profile identical to today: distance 0, ranked first
    assert (gfc["profile_stress"], gfc["profile_growth"], gfc["profile_inflation"]) == (3.0, -2.0, -0.8)
    assert gfc["distance"] == 0 and ranking.index[0] == "gfc_2008" and gfc["relevance"] == 1


def test_impact_is_weighted_sum(settings):
    _, scenarios = load_library(settings)
    impact = fund_impact({"equity_world": 1.0}, scenarios[0])
    assert impact["total"] == scenarios[0].shocks["equity_world"]


def test_note_in_both_languages(pipeline):
    for lang in ("fr", "en"):
        note = build_note(pipeline, lang)
        assert note["title"] and len(note["scenarios"]) == 3
        assert ("Noms des régimes" if lang == "fr" else "Regime names") in note["method"]
        assert "#" in to_markdown(note)
        assert to_html(note).startswith("<!doctype html>")
        assert to_pdf(note)[:4] == b"%PDF"


def test_publish_refuses_simulated_data(pipeline, tmp_path):
    with pytest.raises(NotLiveDataError):
        publish(pipeline, "kmeans", out_dir=tmp_path)
    assert not list(tmp_path.iterdir())


def test_publish_writes_hash_chain(pipeline, tmp_path, monkeypatch):
    monkeypatch.setitem(pipeline.settings["publish"], "require_live_data", False)
    (tmp_path / "index.csv").write_text("date,regime,p_regime,model,data_provider,sha256\n2000-01-03,stress,0.9,kmeans,x,abc\n")
    path = publish(pipeline, "kmeans", out_dir=tmp_path)
    payload = json.loads(path.read_text())
    assert payload["previous_sha256"] == "abc"
    assert payload["episode_rule_sha256"] == rule_fingerprint(pipeline.settings)
    # Each entry keeps how the model's states were named (docs/REGIMES.md).
    assert [s["name"] for s in payload["states"]] == list(pipeline.state_map("kmeans")["name"])
    # A second run on the same market day (holiday, re-run) publishes nothing.
    assert publish(pipeline, "kmeans", out_dir=tmp_path) is None
    rows = (tmp_path / "index.csv").read_text().strip().splitlines()
    assert len(rows) == 3
    assert rows[-1].endswith(hashlib.sha256(path.read_bytes()).hexdigest())


def test_note_shows_impacts_in_euros_when_assets_are_given(pipeline):
    from pfe_drai.i18n import fmt_eur

    assert fmt_eur(-3_160_000, "fr") == "-3,2 M€" and fmt_eur(-3_160_000, "en") == "-€3.2m"
    assert fmt_eur(-450_000, "fr") == "-450 k€"
    note = build_note(pipeline, "fr", aum=50e6)
    assert all("M€" in s["impact"] or "k€" in s["impact"] for s in note["scenarios"])
    assert "encours 50,0 M€" in note["fund"]
    assert "M€" in to_markdown(note) and to_pdf(note)[:4] == b"%PDF"
    assert "€" not in build_note(pipeline, "fr")["scenarios"][0]["impact"]  # no assets, no euros


def test_analogue_days_are_spaced_past_days_with_their_outcome(pipeline, settings):
    from pfe_drai.scenarios.analogues import analogue_days, measured_profiles, selection_history

    _, scenarios = load_library(settings)
    scores, equity = pipeline.scores, pipeline.prices["equity"]
    date = scores.index[-1]
    found = analogue_days(scores, equity, pipeline.episodes, date, scenarios, n=6, spacing=63, exclude_recent=126)
    table = found.table
    assert len(table) == 6 and table["distance"].is_monotonic_increasing
    positions = sorted(scores.index.get_indexer(table["date"]))
    assert min(b - a for a, b in zip(positions, positions[1:], strict=False)) >= 63  # one row per period
    assert scores.index.get_loc(date) - max(positions) >= 126  # recent days left out, outcomes known on `date`
    assert table["worst_drawdown"].le(0.0 + 1e-12).all() or table["worst_drawdown"].notna().all()
    assert 0 <= found.summary["base_episode_share"] <= 1 and found.summary["episode_count"] <= 6
    profiles = measured_profiles(scores, scenarios)
    assert set(profiles) == {s.id for s in scenarios}
    history = selection_history(scenarios, scores, pipeline.probabilities(), date, 3)
    assert [h["lag"] for h in history] == [5, 21] and all(len(h["kept"]) == 3 for h in history)
