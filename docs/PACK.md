# Committee pack

One document a risk manager attaches to the risk-committee file. The committee note (`report`) gives the reading of the
day; the pack adds what a committee asks next: where the loss would come from, whether the signal can be trusted, what
the other markets say, and a table for the decisions taken.

## Getting it

- App: tab *Scénarios et comité*, under the note: **Télécharger le dossier (PDF)** or **(HTML)**. It uses the fund (or
  your own portfolio), the number of scenarios and the fund assets chosen in the tab.
- Command line:

```
python -m pfe_drai --provider fred pack --aum 50                 # PDF, French, balanced fund of 50 M€
python -m pfe_drai --provider fred --lang en pack --format html  # HTML, English, no euro amounts
```

`--fund` picks a model fund of config/funds.yaml, `--aum` is in millions of euros (omit it for impacts in % only),
`--out` names the file (default `dossier-comite-<lang>.<format>`).

## What it holds

1. **Regime and alarm**: regime (with its weather name), stress alarm, and the items for the committee (process items, never trades), with the
   *experimental* tag on Slowdown.
2. **Regime drivers and changes**: the explanation of the note (contributions, nearest change, alarm drivers).
3. **Historical stress tests**: the closest past scenarios, the fund's loss in % and in euros, and the contribution of each asset class
   (the contributions add up to the loss).
4. **Signal performance**: read from the published, sealed entries of track_record/ and the daily scorecard,
   never recomputed: days published, hash chain and Bitcoin anchoring, live stress episodes detected and their latency, false alarms,
   the out-of-sample backtest, and a caveat on the short live period. Chart of the published P(stress) with alarm days.
   For a zone other than the US, only that zone's own bulletins are quoted (the scorecard scores the US publication).
5. **Other zones monitored**: each published region's latest bulletin.
6. **Committee decisions**: an empty table (decision, owner, due date) and a signature line.
7. **Method and limits**, the disclaimer and the data sources.

## Guarantees (tests/test_pack.py)

- Same inputs, same file: the HTML holds no build time and the PDF a fixed creation date. The footer shows the first
  16 hex digits of the SHA-256 of the HTML content, so a printed pack can be matched to its file.
- The stress tests are those of the note (same scenarios, same totals).
- No trade call: phrases such as "achetez", "vendez", "we recommend" are checked absent in both languages.
- The HTML is self-contained (inline CSS and SVG, no script); the PDF uses core fonts, so symbols outside latin-1 are
  written in ASCII (€ becomes EUR) and icons are left out.
