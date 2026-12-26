# Model 13 · Do the same trades survive a change of feed?

**Only four trades lined up across the two ES feeds.** In 91.32 hours when both feeds could support decisions, the one-second replay closed eight trades for a loss of $208.51. The main snapshots closed twelve for a loss of $548.39. Differences in the observed price path affected the setups, forecasts and exits. Replacing the prices of the same trades with MES closes had a smaller effect on the few positions that could be checked.

## Which opportunities recur?

We rebuilt the [signals](../quant/m13_signal.py) and context on each ES feed. Both received the same [2026 model](m13-learn.md) and daily cutoffs from earlier main sessions. For each comparison the [router](../quant/m13_account.py) started a separate $30,000 account with one MES, the ordinary $3.72 round trip and six-second entry and three-second stop delays. These short replays leave the continuous 2021–26 account unchanged.

| ES observations | Candidate decisions | Passed cutoff | Passed with positive net forecast | Trades closed | Gap exits | Net on all trades |
|---|---:|---:|---:|---:|---:|---:|
| All available one-second data | 109 | 14 | 9 | 9 | 3 | −$305.98 |
| One-second data in common hours | 101 | 13 | 9 | 8 | 3 | −$208.51 |
| Main snapshots in common hours | 140 | 17 | 7 | 12 | 0 | −$548.39 |

The last two rows compare **1.11 vs 1.53 decisions per common hour**. The median wait from the latest visit to a level until the decision was 279 seconds on one-second data and 255.5 seconds on snapshots. Each ordinary entry followed its decision by six seconds. The three one-second gap exits followed interruptions of 11, 12 and 13 seconds. All three were profitable, adding $100.09 combined. The replay closed each at the first returning ES observation and locked that account for the rest of the session.

We paired the earliest unused decisions within three seconds on the same date, with the same approach direction and stage. Of **44 pairs**, six shared the exact clock, 39 had levels within one tick, and 24 also had the same reaction type and initial contact within three seconds. The model chose the same direction on 38 pairs. Five cleared the cutoff on both feeds, all in agreement. Four of those resulted in trades on both feeds, with the snapshot entry between one second earlier and three seconds later. A nearby decision can involve a different swing. A wider matching window could also capture some slower responses.

## What changes if MES supplies the prices?

The [replay](../tools/m13_seconds.py) kept the ES side, quantity, entry and exit times, costs, stop decisions and account constraints fixed. It then substituted transaction closes only at the exact recorded seconds. Missing either MES leg left the trade in the full ES account and out of the paired totals.

| Ordinary account | Both MES prices | Original ES net on pairs | One-second ES net on pairs | MES net on pairs | Original ES net on unpaired trades |
|---|---:|---:|---:|---:|---:|
| All one-second data | 8 of 9 | −$322.26 | −$322.26 | −$317.26 | +$16.28 |
| One-second data in common hours | 7 of 8 | −$224.79 | −$224.79 | −$222.29 | +$16.28 |
| Main snapshots in common hours | 7 of 12 | −$444.79 | −$469.79 | −$477.29 | −$103.60 |

On the seven matched snapshot trades, changing to one-second ES reduced net by $25.00. Moving from those ES closes to MES reduced net a further $7.50. The seven matched one-second trades gained $2.50 at MES prices. The two groups contain different positions. The matched subsets are small and selected for data availability. Transaction closes cannot establish executable spreads, market impact or realized slippage.

Under stress with 12/6-second delays and a $6.22 round trip, the common-window accounts still closed eight and twelve positions, losing $217.26 and $545.89 respectively. Across all available one-second data, nine trades lost $329.73. Neither scenario had a cancellation or unresolved order.

## Coverage and reproduction

The [partial source](m3-sources.md) spans March 9 through April 16, 2026, overlapping the main history. The converter excluded March 16–20 because of suspected mixed delivery months. Of 23 remaining partial dates, 22 fell on the full-session calendar. Removing two [roll dates](m5-quality.md) left 385,246 ES observations, including 335,521 with a simultaneous MES close. The one-second replay still used the main feed for cross-market context where available.

At each decision, including a retest, require each feed's latest ES observation to be at most ten seconds old and to have passed its own as-of quality checks. Preserve all subsequent exits even if common coverage ends. Of 339,695 common clock seconds, 328,746 on 19 dates left at least 30 minutes and 45 seconds in the session. Of those eligible seconds, 85.3% fell during 09:30–16:00 Eastern. This uneven coverage cannot establish a typical full-day trading rate or isolate the causal effect of sampling frequency.

With both private tapes and the [study outputs](../tools/m13_study.py) already built, run `python -m tools.m13_study --parts seconds` to rebuild the [aggregates](../artifacts/model13/seconds.json). Run `python -m unittest tests.test_m13_seconds` for [checks](../tests/test_m13_seconds.py) of independent decisions, threshold consistency, incomplete orders, matching and price substitution.
