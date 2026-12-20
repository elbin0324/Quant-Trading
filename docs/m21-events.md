# V21 · What did the market do on the previous visit?

The [detector](../quant/m21_events.py) tracks a confirmed ES price through multiple approaches. A retest needs an observed departure followed by a later observation inside the band. The [forecast comparison](m21-learn.md) gives both models the same opportunities, including first contacts that never produce another visit. Orders, fills and later price paths play no role in choosing the rows.

## From a swing to an active level

1. Use the [V13 swing detector](m13-signal.md) on [ES snapshots](m2-tape.md). Freeze the pivot price P, original direction, excursion H and band at the extreme. H is four times the larger of the pivot's trailing range estimate and $3.72 divided by $5 per point. The band radius is half the range estimate. Round both outward to the next quarter point. A retreat of at least H confirms the extreme. The first return can happen only after that confirmation.
2. Keep the still-open [V15 first visits](m15-learn-plan.md). The first mark reaching or passing the near band edge must be strictly less than B from P, where B is half H rounded outward to a tick. This preserves V15's overshoots that land outside the band but inside B. A mark already at or beyond B cannot seed a chain. An initial overshoot is distinguishable by comparing `visit`, `level` and `band`.
3. The latest accepted first visit replaces the earlier active level of the same **original** direction. A new swing alone does not erase the older chain. There can be one active high and one active low. Identify a chain by `date`, `level_d` and `first_s`. The origin, pivot and confirmation times describe formation. They do not count as visits.
4. The first later snapshot at least B from P completes the response. An exit in the direction of that approach counts as a break. A departure back toward the incoming side counts as a rejection. The next approach requires a subsequent observed return into the band from outside. Oscillation around P without reaching B adds no visit. A leap between opposite outer sides without a band observation supplies no return. Require another observation at least B away on the new side, which can be the landing mark itself. A leap flag accompanies the next qualifying return.
5. A newer level of the same original sign, a segment break or insufficient remaining time ends the watch. A contact needs 30 minutes plus 45 seconds of scheduled runway. A gap longer than ten seconds, a change over 0.5%, a 180-second freeze or a scheduled pause resets history. Use the [V5 quality checks](m5-quality.md) through each first contact. On a repeat, check both the previous departure and current observation. A failure retires the chain at that repeat. It cannot remove an earlier reference from another level's features.
6. When two visits coincide, prefer a new first contact, then the smaller absolute distance to P, then the lower original sign. Emit one row per date and second. Both chains retain the observed visit even when one loses the tie. The winning row records `collision`, `lost_first_s`, `lost_level_d` and `lost_ordinal` so the losing chain can be reconstructed.

For example, a high at 5,004 with H of 3, band radius 0.25 and B of 1.5 is first approached from below at 5,003.75. A move to 5,005.50 completes a break. A return from above to 5,004.25 is visit two. If it retreats to 5,005.50 and comes back to 5,004, visit three remembers a rejection on visit two. The original direction stays +1. The three approaches are +1, −1 and −1.

## Information at the decision

The clock `s` counts Eastern wall-clock seconds from 18:00 on the preceding calendar date. Positive `d` means an approach from below. The trade side is chosen later. Prices and excursion fields use ES points except `mark` and `r`, which are integer ticks. The planned stop `r` is the larger of 12 ticks and B in ticks. The separation B itself has no 12-tick minimum. Each forecast feature is clipped to [−4, 4].

| Inputs | Construction |
|---|---|
| BASE · 14 geometry and reference fields | Approach-relative position divided by B, log₂ planned tick risk relative to 12, log₂ range change, log₂ pivot age relative to ten minutes, daily sine and cosine, signed one-minute price-change balance, distances from five- and fifteen-sample means, room ahead and behind, confluence, and availability and distance of the other active level. The means sample at minute offsets ending at the visit. Reference prices include both means, the preceding 15-minute high and low and the other active level when available. Room excludes references in the band, uses H as the unit and defaults to four when none remains in that direction. |
| BASE · 9 candle fields | [V16](../quant/m16_structure.py) trailing one-, five- and fifteen-minute body and wick balance, compression, overlap and five-minute range. Each trailing candle ends at the observed visit. |
| BASE · 15 external and volume fields | The ten [V16 context fields](m16-context.md) plus availability flags for one-minute NQ and RTY, VIX, ES volume and volume change. Peers stop at least six seconds earlier. Unavailable values enter as zero. Five-minute and pivot-relative peer terms have their own quality checks but lack separate model flags. |
| MEMORY · 16 fields | Repeat indicator, log₂ ordinal, approach reversal relative to the original direction, previous response sign, twice the running break fraction minus one, log₂ duration and time since departure in minutes, previous penetration and rejection distance in units of B, signed body in B and wick balance, previous in-band indicator, leap flag and three previous-volume fields. First visits have all zeros. |

Previous response measurements use the previous approach direction and include the observations from its contact through its first qualifying departure. The wick measure is lower minus upper wick in those oriented coordinates divided by the candle range, floored at one tick. Elapsed time uses seconds between observations. No current response is included.

**Previous volume** requires whole [matched ES minutes](m16-context.md) inside the previous response and released by the new decision. Wait two seconds after each minute ends. The baseline uses at least ten matched minutes among the fifteen already released at the previous contact. Require positive matched volume for each included episode minute. Record availability, log₂ mean volume relative to that baseline and the previous approach's volume-weighted candle pressure. A missing or too-short episode has zero measured minutes and an unavailable flag. Neither pressure measure identifies aggressor trades. The archive supplies sampled prices and delayed minute aggregates, with no assurance that an exchange would have filled an order at a snapshot.

## Reconciliation

The 2020 seed and 2021–26 evaluation contain 115,612 unique decision clocks. All 34,328 first visits match the eligible V15 subset in date, second, sign, origin, pivot, level, visit price, excursion, band, both range estimates and quality. Of those firsts, 354 overshot the band while remaining inside B. Including 299 losing simultaneous visits restores consecutive ordinals for every chain. The longest has 36 visits. The minute cross-check aligned at 108,499 clocks. At the remaining 7,113, the local checks passed without a separate minute archive.

| Period | First visits | Repeat visits | Simultaneous clocks | Repeats with previous volume |
|---|---:|---:|---:|---:|
| 2020 seed | 4,140 | 9,457 | 38 | 6,628 |
| 2021 through December 11, 2026 | 30,188 | 71,827 | 261 | 46,094 |

In evaluation, 30,576 repeats approached from the other side of the original level and 25,775 followed a break on the preceding visit. These counts answer different questions once a chain has several visits. There were 580 repeats with an intervening leap flag.

The detector's `verify_ancestry` function checks the published [event table](../artifacts/model21/events.csv.gz). It reattaches the losing visits, verifies priority and successive ordinals, checks the earlier contact and departure links, and rejects changes to a level's frozen geometry. The losing approach direction is absent from the collision metadata, so the verifier can directly compare a predecessor's direction only when that visit won its clock.

The private replay checked 36 cutoffs on 27 sessions, including first and last visits by year, collisions, leaps, prior-volume cases, unverified rows and a maximum ordinal. Truncating the tape at each visit, masking peer values after the six-second cutoff and removing unreleased minute bars reproduced all 1,162 compared rows exactly. The check includes overlapping prefixes.

Run `python -m unittest tests.test_m21_events` for synthetic reflection, prefix, leap, collision, replacement, lag, discontinuity, runway and V15 parity checks. The historical build uses [the study runner](../tools/m21_study.py) and requires the private tapes. V19 remains separate and unscored.
