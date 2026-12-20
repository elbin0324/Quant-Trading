# V16 · What failed at the level?

**The model could change its mind about taking a trade, but every approved trade still followed the incoming move.** The richer classifier skipped 272 of V15's 529 proposals. Actual rejection rates were 38.2% among the skipped visits and 38.9% among the ones it kept. Removing a large share of the losses sounded good until we counted the winners it removed too. The filter avoided $6,395.89 in losses at the cost of $6,502.80 in gains before position and budget constraints.

[Registered design](m16-plan.md) · [Replay](../artifacts/model18/report.html#account) · [Funded evidence](../artifacts/model16/accounts.json) · [Verification](m16-verify.md)

## What was actually learned?

The [level study](m16-structure.md) encodes how price moved on this and previous approaches, including oriented candle bodies and wicks, pressure, compression, nearby competing references and prior responses. [Cross-market inputs](m16-context.md) add lagged NQ, RTY, VIX and completed ES volume when available. These include transactions and sampled levels, with no traded-side order flow or dealer book. The lagged VIX series begins in July 2023 and the regular volume archive ends July 2026. Missing values are neutral inputs.

Across 30,188 eligible visits we fit [72 chronological boosted ensembles](m16-learn.md), comprising 2,304 small trees. We start with 2020, refit every January using earlier years and evaluate 2021 through December 11, 2026. The primary ten-minute forecast with all inputs had gross-dollar mean squared error 280.839. The geometry model scored 281.188 and simply predicting zero scored 280.753. The full-minus-geometry interval [−1.112, +0.207] includes no change. All forecasts and all visits count in this comparison. The [paired analysis](m16-stats.md) separately reports trading decisions after fees.

## Could the exits be the problem?

Each account starts with USD 30,000. An ordinary one-MES-equivalent round trip costs $3.72, with six seconds of latency. Stress uses $6.22 and twelve seconds with the same approvals. The system monitors sampled prices between decisions and commits the exit when triggered. A gap or a move during the delay can exceed the planned risk. There is no daily trade quota or trade-count cap. A position already open can block later orders.

| Account | Ordinary fills | Ordinary net | Stress net | Ordinary net since 2025 | Stress net since 2025 |
|---|---:|---:|---:|---:|---:|
| V15, original ten minutes | 521 | +$840.63 | −$523.30 | −$202.43 | −$1,038.86 |
| Same approvals, 30 minutes | 520 | +$1,028.10 | −$407.05 | +$15.04 | −$918.86 |
| Same approvals, 30 minutes and farther target | 510 | +$1,714.05 | +$406.52 | −$553.98 | −$1,162.76 |
| V16, all inputs, ten minutes | 23 | −$270.56 | −$358.06 | −$457.17 | −$534.67 |
| V16, ES structure, wider target | 416 | +$1,014.98 | −$50.08 | +$511.15 | +$134.84 |
| V16, all inputs, wider target | 297 | +$865.16 | +$7.66 | +$99.44 | −$250.56 |

The wider target was the most encouraging **secondary** observation. On the 521 original fills, the extra time added $108.75. Moving the profit target farther added another $1,180. Applying occupancy and funding to these longer trades reduced their combined total from $2,129.38 to $1,714.05. The resulting account traded on 203 of 1,482 dates. Its 95% resampling interval for daily net was −$0.74 to +$3.30. The [exit study](m16-paths.md) explains the difference between repricing and funding.

The 294 stop exits in that account cost $15,319.93. The 108 profit-taking exits made $13,071.99 and 107 clock exits added $4,035.71, with one gap loss of $73.72. Large stop dollars partly reflect how an exit is classified. The relevant test changes a rule and follows all the affected paths. There is no evidence here that removing protection is safe. Adding contracts would scale exposure before we have established a reliable edge.

**Decision.** Keep the result for comparison. Change the observation clock and the forecast design in [V17](m17-results.md). Repeated use of the same history and many secondary comparisons prevent a claim of independent validation.
