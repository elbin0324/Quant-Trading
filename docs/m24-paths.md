# V24 · One management decision at the minute mark

[The plan](m24-plan.md) moves the entry to the first outward breach. Every observed eligible sweep remains in the entry population, including those with later interruptions or a move back inside the reference range. The [price engine](m21-paths.md) attaches the same 30-minute stop, profit and time alternatives to each actual delayed entry. [The review code](../quant/m24_paths.py) changes only the prescribed side's outstanding legs when a sale is requested.

## Building a review

Each date, sweep second and delay has one [review record](../artifacts/model24/reviews.csv.gz). Starting at the fill, reconstruct all signed movements from the [observed price changes](../artifacts/model24/traces.json.gz). At the first print 60–69 seconds after the sweep, require a prior entry and uninterrupted observations. Freshness at review means a timely observation satisfying the shared execution continuity checks. The sweep's additional 30-second price-change check applies only at entry selection. The −R stop, the stop ratcheted from the peak after +R and the +3R cap have priority through that print. If any has already triggered, even on the review mark, the review cannot replace the instruction. A previously observed +R alone still permits reviewing the runner.

For an eligible review the two alternatives are to keep the existing protection and target or to send a market sale immediately. The latter is due six or twelve seconds later and uses the first available mark then or afterward. An interruption in transit retains the submission and follows the shared conditional liquidation convention. A sale without an observable settlement has no known cash result. Each leg pays the same one-contract round-trip costs under both choices.

The fitted target `gain` in dollars is `(hold_gross − flat_gross) / 100`. Gross and net path columns are cents. A positive value favors retaining the position. An ineligible review retains the original path, with the same cash in both alternatives and missing training gain. An eligible review without two observed settlements also lacks a training gain. Actual management choices use the [prior-year forecasts](../artifacts/model24/actions.csv.gz).

## Inputs available at the review

Features are clipped to [−4, 4] before annual training standardization. The movement convention is positive in the outward direction. R and the band B are frozen on the range. All observations for these fields end at the review.

| Field | Definition |
| --- | --- |
| `is_open`, `direction` | Opening range indicator and outward market side |
| `risk` | Base-two logarithm of tick risk divided by 12 |
| `age` | Seconds from actual entry to review divided by 60 |
| `sweep_depth`, `response` | Signed distance from the original level at the sweep and at the review, in B |
| `move`, `fill_slip` | Signed movements from sweep to review and from sweep to fill, in R |
| `mae`, `mfe`, `giveback` | Magnitudes of adverse and favorable excursions since entry, then the decline from the favorable peak, in R |
| `at_r` | Whether +R protection has activated |
| `efficiency` | Signed gain since entry divided by total absolute tick movement, zero for a flat path |
| `recent` | Signed movement in R since the last print at least 15 seconds before review, bounded by entry |

**The stressed age feature is outside all annual training ranges.** In each earlier-year ordinary training set the position had aged 51–56 seconds. All 3,385 eligible stressed reviews had aged 45–49 seconds. Their mean standardized age was −19.66. The 12-second simulation therefore combines a changed execution clock with substantial model extrapolation. The unmodified result stays in the comparison. The stressed predictions have no demonstrated calibration at those ages.

## Applying orders

A review sale closes the runner and any still uncommitted early unit. An early unit sold previously, in flight, or triggered on that same mark keeps its original sale. A later hypothetical +R activation and its features are cleared when the review sale is submitted. Static exits and opposite-side alternatives are unchanged. A hold keeps all existing instructions, including the current peak. There is no second review.

The [synthetic tests](../tests/test_m24_paths.py) cover both sides, different delay-specific eligibility, future price perturbations, same-mark priorities, missing observations, unknown settlements and immutable early sales. Across the evaluation dates, 3,307 ordinary and 3,385 stressed sweeps allowed review before funding. The funded learned books submitted 1,272 and 584 review sales respectively. These figures count positions. The ordinary book's $1,543.75 gross gain fell short of its $11,539.44 modeled charges, for a $9,995.69 loss. The funding floor limits subsequent activity.
