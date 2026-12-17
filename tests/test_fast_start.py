"""Fast start (docs/FAST_START.md): the app reuses today's saved download and falls back to it when offline."""

import copy
import pickle

import pandas as pd
import pytest

from pfe_drai import world
from pfe_drai.cli import main
from pfe_drai.data import snapshot as snapshots
from pfe_drai.pipeline import Pipeline


@pytest.fixture
def net(settings, tmp_path, monkeypatch):
    """Synthetic data treated as a network source, a private cache folder, and a count of downloads."""
    s = copy.deepcopy(settings)
    s["data"]["cache_dir"] = str(tmp_path)
    monkeypatch.setattr(snapshots, "NETWORK", ("synthetic",))
    calls = {"n": 0, "fail": False}
    download = Pipeline._download

    def counted(self):
        calls["n"] += 1
        if calls["fail"]:
            raise ConnectionError("no network")
        data = download(self)
        self.provider.release_dated.add("claims")  # as ALFRED does: must survive the saved copy
        return data

    monkeypatch.setattr(Pipeline, "_download", counted)
    return s, calls


def test_first_start_downloads_and_saves_later_starts_reuse_today(net):
    s, calls = net
    first = Pipeline(s, snapshot="daily")
    raw = first.raw
    assert calls["n"] == 1 and first.data_origin["origin"] == "download"
    assert snapshots.path(s).exists()
    again = Pipeline(s, snapshot="daily")
    assert again.raw.keys() == raw.keys() and calls["n"] == 1  # no second download
    assert again.data_origin["origin"] == "saved" and again.data_origin["fetched_at"] == first.data_origin["fetched_at"]
    assert again.provider.release_dated == {"claims"}  # read as if just downloaded
    for name in raw:
        pd.testing.assert_series_equal(again.raw[name], raw[name])
    assert again.state().regime == first.state().regime


def test_failed_download_falls_back_to_the_last_saved_copy(net):
    s, calls = net
    assert Pipeline(s, snapshot="daily").raw
    saved = snapshots.load(s)
    saved.fetched_at = (pd.Timestamp(saved.fetched_at) - pd.Timedelta(days=2)).isoformat()  # not today's any more
    snapshots.path(s).write_bytes(pickle.dumps(saved))
    calls["fail"] = True
    p = Pipeline(s, snapshot="daily")
    assert p.raw and calls["n"] == 2  # tried to download first
    assert p.data_origin["origin"] == "fallback" and "no network" in p.data_origin["error"]
    assert p.data_origin["fetched_at"] == saved.fetched_at


def test_failed_download_with_nothing_saved_still_fails(net):
    s, calls = net
    calls["fail"] = True
    with pytest.raises(ConnectionError):
        assert Pipeline(s, snapshot="daily").raw


def test_offline_never_downloads(net):
    s, calls = net
    with pytest.raises(snapshots.NoSnapshotError):
        assert Pipeline(s, snapshot="offline").raw
    assert Pipeline(s, snapshot="refresh").raw
    assert calls["n"] == 1
    p = Pipeline(s, snapshot="offline")
    assert p.raw and calls["n"] == 1 and p.data_origin["origin"] == "offline"


def test_refresh_downloads_again(net):
    s, calls = net
    assert Pipeline(s, snapshot="daily").raw
    assert Pipeline(s, snapshot="refresh").raw
    assert calls["n"] == 2


def test_publishing_and_commands_never_use_a_saved_copy(net):
    s, calls = net
    assert Pipeline(s).raw
    assert Pipeline(s).raw
    assert calls["n"] == 2 and not snapshots.path(s).exists()  # default: download every time, save nothing
    with pytest.raises(ValueError):
        Pipeline(s, snapshot="sometimes")


def test_saved_copies_are_kept_apart_by_data_settings(settings):
    other = copy.deepcopy(settings)
    other["data"]["start"] = "2010-01-01"
    assert snapshots.path(settings) != snapshots.path(other)
    assert snapshots.key(settings) == snapshots.key(copy.deepcopy(settings))


def test_world_offline_reads_the_newest_saved_day(settings, tmp_path):
    s = copy.deepcopy(settings)
    s["data"]["cache_dir"] = str(tmp_path)
    end = pd.Timestamp("2026-12-15")
    prices, errors = world._cached(s, "tiingo", end, lambda: pytest.fail("offline must not download"), offline=True)
    assert prices.empty and errors
    folder = tmp_path / "world"
    folder.mkdir()
    for day, value in (("2026-12-11", 1.0), ("2026-12-14", 2.0)):
        pd.to_pickle((pd.DataFrame({"spy": [value]}), {}), folder / f"tiingo-{day}.pkl")
    prices, errors = world._cached(s, "tiingo", end, lambda: pytest.fail("offline must not download"), offline=True)
    assert prices["spy"].iloc[0] == 2.0 and errors == {}


def test_prepare_with_local_data_has_nothing_to_download(capsys):
    main(["--provider", "synthetic", "prepare"])
    assert "nothing to download" in capsys.readouterr().out


def test_learn_offline_reads_the_newest_saved_day_or_says_so(settings, tmp_path):
    from pfe_drai.learn import data as learn

    s = copy.deepcopy(settings)
    s["data"]["cache_dir"] = str(tmp_path)
    data, live, errors = learn.fetch(s, "fred", offline=True)
    assert not live and "offline" in errors["FRED"]  # simulated, and says why
    folder = tmp_path / "learn"
    folder.mkdir()
    pd.to_pickle(({"DGS10": pd.Series([4.0])}, True, {}), folder / "fred-2026-12-14.pkl")
    data, live, errors = learn.fetch(s, "fred", offline=True)
    assert live and errors == {} and data["DGS10"].iloc[0] == 4.0


def test_an_unreadable_model_cache_is_recomputed_instead_of_crashing(tmp_path):
    # A cache pickled by another pandas version (Henry's PC after an upgrade) raised in the app's expert mode.
    from pfe_drai.config import load_settings
    from pfe_drai.pipeline import Pipeline

    settings = load_settings(overrides={"data": {"provider": "synthetic", "cache_dir": str(tmp_path)}})
    first = Pipeline(settings).probabilities("gbm")
    cached = list((tmp_path / "models").glob("gbm-*.pkl"))
    assert cached
    for p in cached:
        p.write_bytes(b"not a pickle any pandas can read")
    again = Pipeline(settings).probabilities("gbm")
    assert again.equals(first)
    assert all(p.read_bytes()[:1] == b"\x80" for p in cached)  # rewritten as a fresh pickle
