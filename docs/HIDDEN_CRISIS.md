# Hide-a-crisis test: pre-registration

**Status: pre-registered on 2026-12-18, before any run on real data.** This page fixes what is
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

To be added after the one real run.
