# Public track record and latency page

One page, in English (`track_record/index.html`) and French (`track_record/fr.html`), that shows
every stress alarm and every detection delay: the proof the re-audit asks for ("publish every
latency"; a track record externally timestamped, not dated by git). It is built by the daily
"Publish regime" job, committed next to the records it reads.

In the app, the **Track record** tab opens on the publication history of the selected region (US, UK, Japan,
EM): headline figures, a chart of P(stress) as published each evening over the published regime with the alarm
days marked, and a change log (regime changes, alarm switched on or off, model version), newest first, all read
from the published files (`pfe_drai/publish/history.py`). For the US, the details of the page follow (episodes,
alarms, every published day, verification, challengers, backtest, method) without its header and bulletin, which
the Dashboard and Global board tabs already show. The download button gives the full public page.

## What it shows, and what it keeps apart

**Live record**: what was published each evening, read back from `track_record/` and never
recomputed.

- the latest day (regime, calibrated P(stress), alarm on or off and since when), the number of
  days published, how many are anchored in Bitcoin, and whether the hash chain is intact;
- every stress episode dated by the frozen rule since the first publication, with the delay
  measured against the alarm **as it was published that evening**. A day without a publication
  counts as no alarm. An episode whose 60-day window is still open is "window still open", not
  missed;
- every alarm since the first publication, with the episode it belongs to, or "false alarm" once
  20 business days have passed with no episode starting ("too early to tell" until then);
- every published day with its SHA-256, OpenTimestamps state and links to its files, and the two
  commands anyone can run to check a day.

**Backtest record**: the out-of-sample (walk-forward) backtest of the current configuration,
written once and then frozen (`track_record/backtest/<last day>.json`, stamped too).

- the summary metrics against their targets (detected, median delay over detected and over all
  episodes, false alarms a year, share of calm days in false alarm, Brier and ECE of P(stress));
- P(stress), the detector score and the alarm day by day since 2009, with the episodes;
- the delay of every episode (chart and table) and every alarm, false ones included;
- the reliability table of P(stress), and where the numbers come from (code version, settings
  and episode-rule fingerprints, file hash, timestamp).

The backtest is labelled as such everywhere: it is out-of-sample, but it was computed after the
fact and the detector was chosen in October 2026 with these episodes known
([DETECTION_V2.md](DETECTION_V2.md)). It is evidence; the live record is the proof.

Not published: market prices (data licences, see the re-audit). The page only carries the model's
outputs, episode dates and the drawdown of each episode.

## How it is produced

`python -m pfe_drai --provider fred track-record`, run by `.github/workflows/publish.yml` right
after `publish`:

1. **Backtest record, once per configuration.** If no file in `track_record/backtest/` has the
   current settings fingerprint (`config_sha256`: features, regimes, models, validation and the
   data settings that change results; not the provider or the end date), the backtest is computed
   on real data, written, and stamped with OpenTimestamps. An existing record is never rewritten:
   a new model or threshold gets a new file, and the earlier ones stay in the repository.
   Simulated data is refused, as for `publish`.
2. **Live record.** Every row of `index.csv` is checked: the file's SHA-256 against the index,
   and its `previous_sha256` against the day before. A broken chain is shown on the page and
   makes the job fail.
3. **Pages.** `index.html` and `fr.html` are self-contained (no external script, font or style;
   inline SVG charts, readable without JavaScript). They hold no build time, so rebuilding from
   the same records gives the same files and a holiday run commits nothing.

The page step cannot cost a day of the record: the entry is published and committed first, and a
page failure only turns the run red afterwards.

**OpenTimestamps.** `publish` stamps each day (`ots stamp`, PR #3). A fresh proof only holds
calendar promises; the job runs `ots upgrade` on every `.ots` file (backtest included) at the
start of the next run, which adds the Bitcoin attestation. The page reads each proof and shows
"anchored in Bitcoin", "pending" or "none". Nothing had been published before this page was
added: the first stamped day is the first scheduled run.

## Health of the job

The page says whether the latest entry is up to date: "Latest entry / last market day", checked in
the reader's browser from the NYSE closures embedded in the page, so a page built by a job that
has stopped still says "late". A missed day stays missing and counts as no alarm, never
back-filled. A day published on stale or degraded data is marked "data warning" in the table and
in a notice, from `track_record/health/<day>.json` (written by the job next to the entry, outside
the hash chain). How it is watched, and what to do: [OPERATIONS.md](OPERATIONS.md).

## Model versions

Every configuration has a name (`models.version` in `config/settings.yaml`: v2.1 = detection v2
with the calibrated probability; v2.2 = v2.1 with a real Slowdown regime, [SLOWDOWN.md](SLOWDOWN.md))
and a settings fingerprint. Each published day carries both (`model_version`, `config_sha256`),
and each backtest record carries both. The page lists every backtest record ever written, marks the
current one, and says on which day the published model changed. A change never rewrites what was
published before it: days keep the numbers of the model that made them, and the earlier backtest
record stays next to the new one. Days published before 2026-10-02 carry no version.

## Preview without touching the record

    python -m pfe_drai --provider fred track-record --out preview

writes the pages (and, if needed, a backtest record) into `preview/` and leaves `track_record/`
untouched. On simulated data (`python -m pfe_drai track-record --out preview`) the page is marked
"SIMULATED DATA" and live days are not scored.

## Today's bulletin (top of the page)

The page opens on a bulletin for risk committees, branded **Vigie**: today's US regime, labelled with its
weather name (Expansion = Beau temps, Overheating = Canicule, Slowdown = Ciel couvert, Stress = Tempête) next to
the regime name and probability, the stress alarm, the one-week change in P(stress), a short list of items for the
committee (process items, never buy or sell advice), the other published regions, and four performance figures
(live stress episodes detected and median latency, live false alarms, out-of-sample detection, entries
timestamped). Wording is technical (since 2026-12-15): only the brand and the four weather names are kept from the
presentation's plain-language register. Every figure is read from the published entries, the board
or the recorded backtest; nothing is recomputed. When the page is built without market data (app preview),
the live figures come from the challenger scorecard the daily job wrote. Slowdown carries an
"experimental" tag wherever it is shown (docs/SLOWDOWN_V23.md). A sticky menu links each section.

## Stress episode replay (app)

The app's "Épisode de stress" tab replays a live stress episode from the published entries only
(`pfe_drai/publish/replay.py`): a day slider over the bulletins around the episode start, each shown as
published that evening (weather, alarm, calibrated P(stress), publication time in Paris time, sha256 and
whether it is anchored in Bitcoin), a P(stress) chart with the alarm days and the episode onset, and the
S&P 500 fall from its one-year high when the app runs on live data. Episodes and the alarm latency come from
the challenger scorecard the daily job writes; nothing is recomputed. It says when a bulletin went out
before the NYSE open of the episode's first session, and that one live episode supports no statistical inference.

## Making it public (GitHub Pages)

The repository is public, so the files are already readable on GitHub, but GitHub shows HTML as
source. To serve the page as a website, an **admin of the repository** sets once:

**Settings > Pages > Build and deployment > Source: GitHub Actions.**

The `pages` job of the same workflow then deploys `track_record/` after each daily run (or run
"Publish regime" by hand from the Actions tab). Address: https://axou947.github.io/PFE_DRAI/
(French: `fr.html`). Until it is switched on, the job prints a notice and does nothing.

## Challengers

Candidate models (v2.2 with one change) are published every market day next to it in
`track_record/challengers/<name>/`, with their own hash chain and timestamps, and compared in
`track_record/challengers/scorecard.md`. They never change what is published for v2.2. See
[CHALLENGERS.md](CHALLENGERS.md).

## Global board

The page opens with every published region side by side (US, then UK, Japan and emerging markets, the
regions that passed their pre-registered rule, docs/REGIONS.md): latest published day, regime and its
probability, P(stress), its change since the entry's `previous` week, the alarm, the published days in the
current regime, and the region's chain. The challenger scorecard (`track_record/challengers/scorecard.json`)
follows the US live record. Everything is read from the published files (`pfe_drai/publish/board.py`), never
recomputed, so the board needs no data download: `python -m pfe_drai board`, `GET /board`, `GET /challengers`
and the app's "Global board" tab show the same numbers.

"In this regime since" counts published days only. While the current regime goes back to a region's first
published day the board says "since the record began" instead of guessing an earlier start. A region whose
latest day is 3 or more business days behind the newest is flagged late. The daily job builds the page after
the regions and the challengers, so the board shows that evening's entries.
