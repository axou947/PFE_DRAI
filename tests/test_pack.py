"""Risk committee note (docs/PACK.md): the same figures as the pipeline and the published record, in both languages."""

import copy
import json

import pandas as pd
import pytest

from pfe_drai.pipeline import State
from pfe_drai.publish import publish
from pfe_drai.reporting import build_note, build_pack, charts, to_pack_html, to_pack_markdown, to_pack_pdf
from pfe_drai.reporting.pack import FORBIDDEN, figures, text
from pfe_drai.scenarios import load_library


def _settings(settings):
    s = copy.deepcopy(settings)
    s["publish"].update({"require_live_data": False, "opentimestamps": False})
    return s


class _Day:
    """Stands in for a Pipeline in `publish`: one published day with a given alarm state."""

    def __init__(self, settings, day, on):
        self.settings, self.day, self.on = settings, pd.Timestamp(day), on

    def state(self, model=None):
        p = 0.6 if self.on else 0.1
        return State(
            date=self.day,
            model="combined",
            regime="expansion",
            probabilities={"expansion": 1 - p, "overheating": 0.0, "slowdown": 0.0, "stress": p},
            scores={},
            alarm={"on": self.on, "since": None, "score": 0.7 if self.on else 0.1, "threshold": 0.5, "confirm_days": 3},
            calibration={"combination": "calibrated"},
            data_provider="test",
            is_live_data=True,
        )


def _scorecard(folder, detected=1, latency=-1.0, false_alarms=0):
    path = folder / "challengers" / "scorecard.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    model = {
        "name": "v2.2 (published)",
        "episodes_scored": 1,
        "detected": detected,
        "pending": 0,
        "median_latency": latency,
        "false_alarms": false_alarms,
    }
    episode = {"start": "2026-11-20", "calls": {"v2.2 (published)": {"status": "detected", "latency_days": int(latency)}}}
    path.write_text(json.dumps({"models": {"v2.2 (published)": model}, "episodes": [episode]}), encoding="utf-8")


@pytest.fixture(scope="module")
def records(settings, tmp_path_factory):
    """Eight published days, the alarm from the fourth (2026-11-19), and a scorecard: one stress episode detected a day ahead."""
    folder = tmp_path_factory.mktemp("track_record")
    s = _settings(settings)
    days = pd.bdate_range("2026-11-16", periods=8)
    for d in days:
        publish(_Day(s, d, d >= days[3]), out_dir=folder)
    _scorecard(folder)
    return folder


@pytest.fixture(scope="module")
def note_fr(pipeline, records):
    return build_pack(pipeline, "fr", aum=50e6, records_dir=records)


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_note_is_built_in_both_languages_and_is_reproducible(pipeline, records, lang):
    pack = build_pack(pipeline, lang, aum=50e6, records_dir=records)
    page = to_pack_html(pack)
    assert page == to_pack_html(build_pack(pipeline, lang, aum=50e6, records_dir=records))  # same inputs, same file
    pdf = to_pack_pdf(pack)
    assert pdf[:4] == b"%PDF" and pdf == to_pack_pdf(pack)  # fixed creation date: same bytes
    assert b"Inter" in pdf  # the typeface is embedded, so the PDF looks the same on every computer
    for n in range(1, 9):  # the eight numbered sections, in order, after the summary
        assert f"<h2>{n}. " in page
    assert page.index("<h2>1. ") < page.index("<h2>8. ")
    assert page.count("<svg") >= 7 and "<script" not in page  # self-contained, no script
    text_ = page.lower() + to_pack_markdown(pack).lower()
    assert not [phrase for phrase in FORBIDDEN if phrase in text_]  # a committee aid, never a trade call
    assert ("M€" if lang == "fr" else "€") in page


def test_summary_has_four_key_figures_and_the_key_messages(note_fr):
    x = text(note_fr)
    assert [k["label"] for k in x["kpis"]] == [
        "Régime de marché",
        "P(stress) calibrée",
        "Alarme de stress",
        "Stress test le plus sévère",
    ]
    assert 6 <= len(x["key"]) <= 8
    assert x["key"][0].startswith(("Régime ", "Changement de régime"))
    assert any(k.startswith("Stress tests : ") for k in x["key"])
    worst = min(note_fr["totals"])
    assert f"{worst * 100:.1f}".replace(".", ",").replace("-", "−") in x["kpis"][3]["value"]


def test_history_and_dashboard_come_from_the_pipeline(pipeline, note_fr):
    h = note_fr["history"]
    assert len(h["dates"]) == 252 and h["dates"][-1] == note_fr["date"]
    probs = pipeline.probabilities(note_fr["model"])
    last = probs.loc[note_fr["date"]]
    assert sum(h["probabilities"][r][-1] for r in h["probabilities"]) == pytest.approx(1, abs=1e-3)
    assert h["p_stress"][-1] == pytest.approx(last["stress"], abs=1e-4)
    assert h["equity"][0] == pytest.approx(100)
    rows = {r["feature"]: r for r in note_fr["monitor"]}
    vix = pipeline.prices["vix"].loc[: note_fr["date"]].dropna()
    assert rows["vix_level"]["level"] == pytest.approx(vix.iloc[-1])
    assert 0 < rows["vix_level"]["percentile"] <= 1
    assert rows["drawdown"]["level"] <= 0  # a drawdown is shown as a fall, in %


def test_library_holds_every_scenario_worst_first(settings, note_fr):
    _, scenarios = load_library(settings)
    lib = note_fr["library"]
    assert len(lib) == len(scenarios) and [r["total"] for r in lib] == sorted(r["total"] for r in lib)
    assert sum(r["selected"] for r in lib) == len(note_fr["totals"])
    assert sorted(r["total"] for r in lib if r["selected"]) == sorted(note_fr["totals"])


def test_charts_are_deterministic_and_ready_for_the_pdf(note_fr):
    figs = figures(note_fr)
    assert figs == figures(note_fr)
    for key in ("probs", "equity", "dims", "contrib", "alarm", "library", "live"):
        assert figs[key].startswith("<svg") and figs[key].endswith("</svg>"), key
    pdf_svg = charts.for_pdf(figs["library"]).decode()
    assert "<title>" in figs["library"] and "<title>" not in pdf_svg and 'font-family="Inter"' in pdf_svg


def test_pack_crash_tests_match_the_note_and_add_up(pipeline, records):
    pack = build_pack(pipeline, "fr", aum=50e6, records_dir=records)
    note = build_note(pipeline, "fr", aum=50e6)
    assert [s["name"] for s in note["scenarios"]] == pack["scenario_names"]
    for i, total in enumerate(pack["totals"]):
        assert note["scenarios"][i]["impact"].startswith(f"{total * 100:.1f}".replace(".", ","))
        assert sum(c["cells"][i] for c in pack["contrib"]) == pytest.approx(total)  # contributions add up to the loss


def test_pack_quotes_the_published_record_as_published(pipeline, records):
    pack = build_pack(pipeline, "fr", records_dir=records)
    live = pack["live"]
    assert live["days"] == 8 and live["first"] == "2026-11-16" and live["chain_ok"]
    assert live["track"] == {"episodes": 1, "detected": 1, "median_latency": -1.0, "false_alarms": 0}
    assert [a for _, _, a in live["series"]] == [False] * 3 + [True] * 5
    page = to_pack_html(pack)
    assert "8 entrées publiées en suivi réel depuis le 16/11/2026" in page
    assert "latence médiane 1 jour avant le début" in page
    en = to_pack_html(build_pack(pipeline, "en", records_dir=records))
    assert "1 of 1 stress episode(s) detected, median latency 1 day before onset" in en
    assert "€" not in to_pack_html(pack).split("<h2>5.")[0].split("<h2>4.")[1]  # no assets given: no euros


def test_pack_says_so_when_nothing_is_published(pipeline, tmp_path):
    pack = build_pack(pipeline, "en", records_dir=tmp_path)
    assert pack["live"]["days"] == 0 and pack["live"]["track"] is None
    page = to_pack_html(pack)
    assert "No entry published yet." in page and figures(pack)["live"] == ""
    assert to_pack_pdf(pack)[:4] == b"%PDF"


def test_markdown_holds_every_section(note_fr):
    md = to_pack_markdown(note_fr)
    for n in range(1, 9):
        assert f"\n## {n}. " in md
    assert "| Actions monde |" in md and "Messages clés" in md
