# V20 · Which losses disappeared by settlement?

The V17 breadth account under stress never closed a position more than USD 300 below the session’s opening balance. It still crossed that threshold on **two dates** while a position was open. An exit can recover before the simulation books it. The reverse also happens when an already submitted order waits through an adverse move.

[Reconstructed accounts](../artifacts/model20/evidence_accounts.csv) · [Examples](../artifacts/model20/evidence_examples.csv) · [Calculation](../tools/m20_evidence.py) · [Current receipt audit](m20-execution.md)

## Comparing the same orders

These are historical simulations on ES marks with one MES contract’s dollar value. They use the published entry, exit and intervening price extremes. Each row is a separate account, and many orders recur across accounts. No V19 market return is included.

| Book | Priced trades | Loss over reserve, closed / observed | Loss over USD 120, closed / observed | Worst trade while open, including exit | Dates down over USD 300, closed / observed |
|---|---:|---:|---:|---:|---:|
| V15 original, ordinary | 521 | 107 / 154 | 3 / 4 | $252.47 | 0 / 0 |
| V16 early full, stress | 23 | 6 / 6 | 2 / 2 | $316.22 | 1 / 1 |
| V16 wider V15 target, ordinary | 510 | 157 / 222 | 4 / 4 | $252.47 | 1 / 1 |
| V17 breadth, ordinary | 456 | 60 / 79 | 6 / 7 | $161.22 | 0 / 0 |
| V17 breadth, stress | 453 | 49 / 77 | 10 / 15 | $192.47 | 0 / 2 |

V16’s wider account here uses its funded 510 entries. The [fixed-list exit comparison](m16-paths.md) repriced 521 positions and allowed hypothetical overlaps. Their loss counts differ because a longer hold changes the next available entry.

## Two examples

On April 7, 2025, V17 breadth had already booked losses of $118.72 and $47.47 under stress. Its next short entered at 5,086.50. The highest observed mark through settlement was 5,114.50. At $5 per point and $6.22 of round-trip cost this trade was down $146.22, giving a **$312.41** deficit from opening cash. It closed at 5,102.75 for an $87.47 loss. The final daily loss was $253.66.

On April 9, 2025, the same account had already lost $144.97. Its next short was down $162.47 at the worst sampled mark. The deficit reached $307.44 before settling at $294.94. The $300 budget limited new submissions on realized cash. It could not limit slippage or protect a position already in flight.

## How to read the evidence

For each long take the lowest mark from entry through settlement inclusive. For a short take the highest. Multiply the adverse move by $5 per point, then add the full assumed friction once, $3.72 ordinary or $6.22 under stress. The resulting positive amount is maximum adverse excursion (`mae_usd`). A trade’s reserve is its planned stop distance plus the corresponding cost. In the account table `interim_beyond_reserve` and `interim_beyond_120` count strict overruns. `max_mae_usd` is blank for accounts with no settled orders.

Take earlier realized net on the same date minus the current position’s adverse excursion. The lowest of these marks and zero is the signed trough from opening cash. Compare `worst_marked_intraday_usd` and `days_marked_beyond_300` with the corresponding settled fields. Summing separate positions’ worst losses would give a different measure. This calculation keeps the original routing and exposure unchanged. Sampled lows and highs can miss worse moves, and ES cannot establish the executable MES bid or ask.

From the project root with the packaged V15–19 evidence, run `python -S -m tools.m20_evidence` to print the tables without overwriting files. Run `python -S -m unittest tests.test_m20_evidence` for [synthetic schema and risk checks](../tests/test_m20_evidence.py).
