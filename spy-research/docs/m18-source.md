# V18 · Do the pilot gains survive another source of prices?

**Yes, on the same dates and decisions.** Repricing all 83 pilot contacts at the [M2 ES snapshots](m2-tape.md) gave +$591.24 ordinary net with the ten-minute hold and −$22.51 with the earlier release. The two price sources cover the same market moves. This check cannot establish whether the gain persists on other dates.

[Follow-up protocol](m18-plan.md) · [Frozen contacts](../artifacts/model15/cadence.csv.gz) · [Pilot availability](../artifacts/model18/basis.csv) · [M2 prices relative to contact](../artifacts/model18/source.csv.gz) · [Results](../artifacts/model18/source.json)

## Keep the decision, change the source

Take all 83 initial visits from the one-second arm of the [V15 cadence pilot](m15-cadence.md). Keep each contact time, incoming direction and first crossing time from that pilot. The contact detector and barriers never run on M2. A second source can show a different price when the detector fires.

Use the latest M2 mark at or before contact to check continuity. No such mark within ten seconds leaves the alternate path unsupported. For both exits, enter on the first observed M2 snapshot at least six or twelve seconds after contact. The early exit uses the original one-second crossing plus the same delay, capped at ten minutes from contact. The fixed exit always uses the ten-minute clock. Take the first M2 price at or after each due time. An earlier crossing during entry delay still commits the order. These rules preserve the original interruption conventions and do not interpolate a mark.

Both delays priced all 83 contacts on M2 without interruption. One MES is valued at $5 per point using ES as a proxy, with ordinary costs of $3.72 and stress costs of $6.22. All dollar totals below come solely from M2. Observations can overlap and positions have no account limits.

| Original exact ES and MES coverage | Contacts | Early gross | Fixed gross | Early net | Fixed net |
|---|---:|---:|---:|---:|---:|
| Both endpoints, ordinary | 74 | +228.75 | +727.50 | −46.53 | +452.22 |
| An endpoint missing, ordinary | 9 | +57.50 | +172.50 | +24.02 | +139.02 |
| All, ordinary | 83 | +286.25 | +900.00 | −22.51 | +591.24 |
| Both endpoints, stress | 72 | +577.50 | +1,012.50 | +129.66 | +564.66 |
| An endpoint missing, stress | 11 | +61.25 | +213.75 | −7.17 | +145.33 |
| All, stress | 83 | +638.75 | +1,226.25 | +122.49 | +709.99 |

## What the comparison can resolve

On the 74 ordinary exact pairs, the original ES gross was +$688.75. M2 raised this by $38.75 in total. The mean absolute difference was $2.72 a trade. On the 72 stressed pairs the original ES gross was +$901.25. M2 raised this by $111.25, with a $3.45 mean absolute difference. Those differences combine a change of source and the wait for the next M2 snapshot.

The M2 gross was positive even in the two groups lacking complete original endpoints. This weakens the explanation that missing pairs alone produced the pilot result. It does not supply the missing ES or MES prices in the pilot. The alternate feed has neither executable quotes nor contract identifiers. It also cannot establish that the same decisions would have been discovered using roughly three-second observations. The sample contains just 18 contact dates among 20 available nonroll sessions.

Run `python -m tools.m18_source` to validate the stored prices and recreate the totals. The [script](../tools/m18_source.py) records entry and exit differences from the original pilot contact in quarter-point ticks. Run `python -m unittest tests.test_m18_source` for controlled checks. Add `--rebuild` to the first command to reprice from the private M2 archive.
