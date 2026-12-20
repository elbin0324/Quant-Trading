# V18 · Does an ES–MES price gap last until entry?

**Only 31 of 120,278 observed price gaps lasted six seconds without a reset or interruption.** Even granting the best delayed entry in each run and a return to parity, nine could cover $3.72. They occurred on four of the 23 partially observed dates. The longest observed run lasted ten seconds from first to last mark. None survived twelve seconds.

[Protocol](m18-plan.md) · [Coverage and results by session](../artifacts/model18/persistence.json) · [Signed differences](../artifacts/model18/persistence.csv.gz) · [Fixed level contacts](../artifacts/model18/basis.json)

## What would pay us?

If ES incorporates information first, a trader might try to buy the smaller MES contract while its price is still low relative to ES, or sell while it remains high. For the original discrepancy to pay, it must survive until the order arrives. Suppose at the first observation ES exceeds MES by a point. If the gap is a quarter point by entry, convergence to parity contributes just $1.25 for one MES. The remaining gain or loss depends on movement in ES itself.

Write the gap as ES minus MES in points. Let the side equal +1 for a buy and −1 for a sale. The exact gross change on one MES is

    $5 × side × change in ES
    + $5 × side × (gap at entry − gap at exit).

We grant convergence to zero and take the favorable side of the gap, so the second term equals $5 times the absolute gap at entry. We give no credit here for overshooting parity, a second discrepancy arising later, or a favorable common ES move. One MES is exposed to that common move. A signal can be right about convergence yet lose money if ES moves to meet MES.

## The opportunity set on the observed tape

Use the [partial one-second data](m3-sources.md) from March 9 through April 16, 2026. The original conversion excluded a suspected mixed-contract week. Here we retain all 23 remaining partial dates, including the last evening fragment. The separate frozen contact study inherits the earlier pilot's 20-date calendar and eligibility checks.

On each date take paired ES and MES trade closes stamped in the same second. Begin a new run whenever the gap becomes nonzero after parity, a sign change or a missing record. Age is zero on the first mark. A six-second delay requires at least seven consecutive paired seconds of the same nonzero sign. Allow one entry per run at its largest absolute gap after reaching the stated age. A trader could not choose that mark in advance.

| Delay | Runs old enough | Gross at best marks | Positive at $1.22 | Positive at $3.72 | Positive at $6.22 |
|---|---:|---:|---:|---:|---:|
| None | 120,278 | $159,382.50 | 120,278 | 551 | 82 |
| 6 seconds | 31 | $126.25 | 31 | 9 | 6 |
| 12 seconds | 0 | $0 | 0 | 0 | 0 |

The three charges require at least one, three and five ticks respectively to earn a positive surplus. The next table allows an oracle to skip every losing opportunity. Each cell gives total positive surplus after the indicated charge and the number of dates with at least one such gap. These are sums of hypothetical, potentially overlapping opportunities. No account was run.

| Delay | Commission only, $1.22 | Ordinary, $3.72 | Adverse, $6.22 |
|---|---:|---:|---:|
| None | $12,643.34 on 23 dates | $749.03 on 22 | $407.46 on 11 |
| 6 seconds | $88.43 on 13 | $56.52 on 4 | $38.93 on 2 |
| 12 seconds | $0 on 0 | $0 on 0 | $0 on 0 |

March 27 and April 8 contributed $55.21 of the $56.52 six-second ordinary surplus. Even the oracle found opportunities above that bill on only four dates. This limits the activity attributable to **one repeatedly observed price discrepancy** under the proposed delay. It leaves open the possibility of events between sampled marks and outside the recorded hours.

## Why matching the endpoints gives a different answer

At each observed nonzero gap, inspect the mark exactly six or twelve seconds later. The two endpoints can agree in sign even if the original gap disappears and another appears before the hypothetical fill. If any intermediate price is missing, classify a matching pair as interrupted. Each column starts with the same 148,738 nonzero signal seconds and counts every signal, including several within one run.

| State at the delayed mark | 6 seconds | 12 seconds |
|---|---:|---:|
| Same sign throughout | 54 | 0 |
| Same sign again after observed parity or reversal, no gaps | 19,493 | 15,898 |
| Same sign but intervening records missing | 6,980 | 10,551 |
| Paired, but now zero or opposite | 100,323 | 99,958 |
| No ES observation at arrival | 17,819 | 18,159 |
| ES present but no MES observation at arrival | 4,015 | 4,069 |
| Beyond session end | 54 | 103 |

Ignoring intermediate resets and gaps leaves 26,527 matching endpoint pairs at six seconds. Only 54 stayed continuously aligned on the sampled marks. Allowing one best entry per **arrival run** with an observed signal of the same sign exactly one delay earlier gives the following sensitivity. This relaxation permits a different discrepancy at entry. It can matter for an irrevocable order.

| Delay and charge | Eligible arrival runs | Positive runs | Positive dates | Oracle surplus |
|---|---:|---:|---:|---:|
| 6 seconds and $3.72 | 24,929 | 188 | 19 | $306.89 |
| 12 seconds and $6.22 | 24,880 | 26 | 6 | $109.53 |

## Limits and reproduction

Of 437,988 ES observations, 380,406 had a same-second MES close. Across 56,686 breaks between paired records within dates, 1,001,481 seconds lacked a pair. This count omits time outside the first and last paired records. A gap could reflect missing data or an absence of trades. Either breaks observed continuity. Two closes in one second can occur at different instants, at different sides of the spread, and with no next executable quantity there. Contract identifiers are unavailable. Continuous sign on these marks cannot establish a single stale quote or prove that ES led the move. The sample cannot rule out pricing opportunities on unobserved seconds.

The [evidence file](../artifacts/model18/persistence.csv.gz) stores one row per uninterrupted sequence of ES seconds. Each row gives the session date, first second end since 18:00 Eastern and signed ES minus MES differences in quarter-point ticks separated by spaces. A zero is parity, `x` indicates missing MES and a break between rows indicates missing ES. The file omits the underlying prices.

Run `python -m tools.m18_persistence` to reconstruct the [daily and pooled totals](../artifacts/model18/persistence.json) using the standard library. Run `python -m unittest tests.test_m18_persistence` for boundary, missingness and accounting checks. With the private converted arrays, coverage file and NumPy installed, `python -m tools.m18_persistence --rebuild` checks the [one-second source](m3-sources.md) calendar and exact counts before regenerating the differences. The [calculation](../quant/m18_persistence.py) uses integer ticks and charges in cents.
