# Risk committee note

The document a risk manager attaches to the risk-committee file: one note, in French or English, as PDF, HTML or
Markdown, that can be circulated after a read-through by the risk function. It replaces the former short note and
"committee pack" (one document, so the figures can never disagree).

## Getting it

- App: tab *Scénarios et comité*, section **Note de comité des risques**: preview of the printed note, then
  **Télécharger la note (PDF)**, **(HTML)** or **Texte (Markdown)**. It uses the fund (or your own portfolio), the number
  of scenarios and the fund assets chosen in the tab.
- Command line (`report` and `pack` build the same note; `report` defaults to Markdown, `pack` to PDF):

```
python -m pfe_drai --provider fred pack --aum 50                 # PDF, French, balanced fund of 50 M€
python -m pfe_drai --provider fred --lang en report --format html  # HTML, English, no euro amounts
```

`--fund` picks a model fund of config/funds.yaml, `--aum` is in millions of euros (omit it for impacts in % only),
`--out` names the file (default `note-comite-fr.<format>` / `committee-note-en.<format>`).
- API: `GET /report?fmt=pdf|html|md&lang=fr|en`.

## What it holds (8 A4 pages)

**Executive summary**: four key figures (regime with its weather name and probability, calibrated P(stress) with its
1-week and 1-month change, stress alarm, most severe stress test in % and euros), seven key messages built from the
data (regime and how long it has lasted, alarm, scores and largest contribution, nearest regime change, stress tests,
worst scenario of the whole library, signal reliability), the items for the committee and the 12-month P(stress) chart.

1. **Market regime**: regime probabilities over 12 months (stacked), reference equity index (base 100) with the
   displayed regime as bands, the three dimension scores with their rule thresholds (small multiples), a table of
   scores, 1-week and 1-month changes and gaps to threshold, then duration and transition base rates (outlook.py).
2. **Drivers and market dashboard**: contribution of each input to its dimension score (explain.py), the explanation
   sentences, and a dashboard of the inputs in their own units (VIX in points, volatility and drawdown in %, slope and
   breakevens in bp...) with 1-week and 1-month changes, z-score and historical percentile.
3. **Stress alarm**: calibrated P(stress) and detector score over 12 months with the threshold and the alarm days, the
   alarm status and trigger rule, what moved the probability over the week (occlusion), calibration (Brier, skill, ECE).
4. **Historical stress tests**: the fund's allocation, the impact of every scenario of the library (selected ones in
   colour), the selected scenarios in % and euros with why they were selected, and the contribution of each asset class.
5. **Signal reliability**: the published, sealed record (days, hash chain, Bitcoin anchoring, live episodes, false
   alarms), the published P(stress) chart, the out-of-sample backtest as published and as recomputed on the note's data,
   and a calibration diagram.
6. **Other zones monitored**: each published region's latest regime and alarm.
7. **Committee decisions**: agenda item, decision, owner, due date, and three sign-off boxes (prepared, reviewed,
   approved).
8. **Method, limits and disclaimers**: method and limits, regime definitions, glossary, disclaimers and data sources.

Language: technical and professional (the weather names appear only next to the regime name). Items for the committee
are process items, never trades.

## Guarantees (tests/test_pack.py)

- Same inputs, same file: the HTML holds no build time and the PDF a fixed creation date. Every PDF page footer and the
  HTML footer show the first 16 hex digits of the SHA-256 of the HTML content, so a printed note can be matched to its file.
- The stress tests are those of `build_note` (same scenarios, same totals); contributions add up to the loss.
- History, dashboard levels and P(stress) are the pipeline's own values (checked against it).
- No trade call: phrases such as "achetez", "vendez", "we recommend" are checked absent in both languages.
- The HTML is self-contained (inline CSS and SVG, no script). The charts are drawn once as SVG
  (pfe_drai/reporting/charts.py) and used by both the HTML and the PDF, so they always show the same thing.
- The PDF embeds the Inter typeface (SIL Open Font License, pfe_drai/reporting/fonts/), so it looks the same on any
  computer and prints €, −, « » and accents correctly.
