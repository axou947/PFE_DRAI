# Fast start and offline mode

Opening the app on real data used to mean, at every start: downloading every series again (FRED, ALFRED vintages,
Tiingo), then refitting the models when the data had changed. On the day of a demo, that is a few minutes of waiting
and a dependency on the network.

## What the app does now

- **First start of the day**: it downloads as before, then saves a copy of the data in
  `data_cache/snapshots/` (one file per data source and data settings, overwritten each time).
- **Later starts the same day**: it reads that copy, so no download, and the fitted models are found in
  `data_cache/models/` (same data, same cache key): the app opens in seconds.
- **Download fails** (no network, API down, key missing): it shows the last saved copy, with a warning in the sidebar
  giving its date and time. With nothing saved yet, the error is shown as before.
- The sidebar always says when the data was downloaded. **Retélécharger les données** forces a new download, for
  example after the Wall Street close.
- **World markets**: already kept one download per day in `data_cache/world/`; offline, the newest day kept is read.

Publishing (`publish`, the daily GitHub Action) and every other command **never** use the saved copy: a published
bulletin is always built from a fresh download.

## Before a demo

The evening before or the morning of, with a network and the keys set:

```
python -m pfe_drai --provider fred prepare
```

It downloads, saves, fits the models the app needs and saves the world markets, then prints the time of each step.
The app then opens in seconds the same day:

```
python -m pfe_drai --provider fred app
```

To be independent of the network altogether (a room without Wi-Fi), start it offline: it never downloads and reads
the last saved copy, whatever its date, which the sidebar shows.

```
python -m pfe_drai --provider fred app --offline
```

The saved copy is the data as downloaded: the regime of the day is the one of that date, not a new one. Anything
published (track record, scorecard) is read from `track_record/` as usual.

## Details

- Settings are untouched: the mode is chosen by the caller (`Pipeline(..., snapshot="daily" | "refresh" | "offline")`,
  default `None` = download every time), so the settings fingerprint and the model cache keys do not change.
- The copy keeps which series are dated by release day (ALFRED first releases) and whether the data is live, so it is
  read exactly as a fresh download.
- Written to a temporary file then renamed: an interrupted write never leaves a broken copy. An unreadable copy is
  ignored.
- Synthetic and csv data are local: nothing is saved for them.
- Tests: tests/test_fast_start.py, and the app test `test_app_says_where_the_data_comes_from_and_opens_offline`.
