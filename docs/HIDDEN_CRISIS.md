# Hide-a-crisis test: pre-registration

**Status: PASSED on 2026-12-18** (one real run, results at the bottom). Pre-registered the same day, before any run on real data. This page fixes what is
tested, on which data and how the result decides. It is committed and pushed before the one
real run; the results are added under "Results" afterwards and nothing above that heading
changes. Code: `pfe_drai/validation/hidden.py`, command `python -m pfe_drai --provider fred hide-crisis`.

## Why

Risk R8 of the portfolio (added at Jalon 3): with only 11 out-of-sample crises, the alarm could
have "learned them by heart". The Jalon 3 test plan fixed test T6 on 2026-12-15: *remove each
crisis from the training, one at a time, and measure its detection delay; expected: detected
within 5 days*. This page turns T6 into code and adds a harder variant.

## What is tested

The published model v2.2 (`combined`: jump + gbm + onset, alarm = highest stress probability,
threshold 0.5 for 3 days), with its published settings. No setting changes and nothing is published.

"Hiding" an episode = dropping its days from the rows every component (jump, gbm, onset) is
fitted on, in every refit of the walk-forward, including the refits made during and after it.
The hidden days run from `horizon_days` + 5 business days before the dated start to
`horizon_days` after the later of its end and start + `after_start_days` (so the onset target
of the episode is never learned). Predictions still read every day: only what is learned changes.

- **Part A (T6 as written)**: each of the out-of-sample episodes (dated by the frozen rule, from
  2009-04) is hidden alone; its latency is measured again.
- **Part B (harder)**: the deepest episode of the training years (before the out-of-sample period,
  on real data the 2008 crisis) is hidden from every window; all out-of-sample episodes are scored again.

What Part A can and cannot show, said before the run: the walk-forward already fits every model
on the past only, so a crisis is never in the training window before it starts. Part A only adds
the refits made during and after it. If Part A gives the published latencies back, it confirms
that the published latencies never used the crisis itself. Part B is the real test of memorisation:
the later crises must be found without the one crisis every model has seen.

## Decision rule (fixed now)

- **Part A passes** if every out-of-sample episode is still detected with a latency of 5 business
  days or less (`validation.targets.max_median_latency_days`), as T6 says.
- **Part B passes** if every out-of-sample episode is still detected, the median latency over all
  episodes stays at 5 days or less and the false positives stay at 1.5 a year or less (the
  product targets, `validation.targets`).
- **The test passes** if both parts pass.

If it fails: v2.2 is not retuned on this result (that would need its own pre-registration).
The portfolio applies plan B of R8: fewer settings, the probability always shown, the decision
left to the committee.

## Results

### The one real run (2026-12-18, GitHub Actions run 50352280516, data to 2026-12-17)

`python -m pfe_drai --provider fred hide-crisis`, out-of-sample from 2009-04-03. Full output:
[experiments/hidden_crisis_real.txt](experiments/hidden_crisis_real.txt). The live episode of
2026-11-20 is now dated by the frozen rule, so 12 out-of-sample episodes are scored, not 11.

| start      | max drawdown | published | Part A (itself hidden) | Part B (2008 hidden) |
|------------|-------------:|----------:|-----------------------:|---------------------:|
| 2010-05-20 | −15.7%       |  −8       |  −8                    |  −8                  |
| 2011-08-04 | −18.6%       |  +1       |  +1                    |  +5                  |
| 2011-12-19 | −10.4%       | −17       | −17                    | −17                  |
| 2015-08-24 | −11.9%       |  +4       |  +4                    |  +2                  |
| 2016-01-13 | −13.0%       |  −2       |  −2                    |   0                  |
| 2018-02-08 | −10.1%       |  +2       |  +2                    |  −2                  |
| 2018-12-14 | −19.3%       | −18       | −18                    |  −2                  |
| 2020-02-27 | −33.7%       |   0       |   0                    |  −1                  |
| 2022-02-22 | −12.9%       | −20       | −20                    | −20                  |
| 2022-05-05 | −24.5%       |  −5       |  −5                    |  −5                  |
| 2025-03-13 | −18.8%       |  −3       |  −3                    |  −3                  |
| 2026-11-20 | −11.6%       |  −1       |  −1                    |  −1                  |

| run                         | detected | median lat. (all) | FP / yr | false alarm |
|-----------------------------|---------:|------------------:|--------:|------------:|
| published walk-forward      | 12/12    | −2.5              | 1.13    |             |
| Part B: 2008-01-08 hidden   | 12/12    | −2.0              | 1.19    | 4.9%        |

- **Part A: PASS.** Every episode is detected within 5 days with itself left out of every fit, and
  the latencies are exactly the published ones: as expected above, the walk-forward never used a
  crisis to detect that same crisis.
- **Part B: PASS.** With the 2008 crisis (the deepest episode of the training years, −19.0% by
  the rule's dating) left out of every fit, the 12 later episodes are still all detected, median
  latency −2 days, 1.19 false positives a year (targets: 5 days, 1.5 a year). The worst case moves
  from +4 to +5 days (2011-08), right at the limit.
- **The test passes.** It lowers risk R8 but does not remove it: 12 episodes remain few, and the
  model's design was chosen on simulated data and on the 1999-2009 holdout, which this test does not redo.

Nothing was retuned after this run; v2.2 and its settings fingerprint are unchanged.
