# V18 · Can the way we trade pay for execution?

Frozen before scoring V18. The source archives, summary distributions and prior models have been studied. This is a diagnostic of two economic mechanisms, with **no new fit, no strategy promotion and no new holdout claim**. All amounts are USD, one MES, $5 a point. Report per opportunity including idle clocks. This is separate from the V16–17 $30,000 accounts. No orders leave this project.

## Supplying liquidity at a level

Use [Novak dated MES](m3-volume.md) by prior-session ES volume leader and matching expiry, all 259 session dates. Each half hour from 10:30 to 15:30 Eastern inclusive, use only the 30 completed minutes ending one minute before T. Require all bars, last close strictly inside that high-low range. Fade at the nearer extreme, buy the low or sell the high. Ties idle. For a paired control also price the same side two ticks nearer and two ticks farther in separate hypothetical orders. Require the T opening print to be strictly on the passive side of all three limits or skip all three. No switching.

Idealized activation just after that print, scheduled expiry at T+5 minutes exclusive. Fixed exit at T+15 minute open. A strict trade through the posted price while live forces a fill at the limit, an exact touch is optional. In the delayed sensitivity, a crossing in the first minute alone is optional. Keep the same expiry. Report missing marks and windows separately. No best-price, priority or immediate submission guarantee. Outcomes are conditional on the assumed prices and timing. No managed stops or leverage claims.

Primary fee plus exit friction $2.47, fee-only $1.22 and adverse $3.72. Show mandatory dollars A, positive and absolute negative optional dollars W and L. Conditional interval [A−L,A+W]. Under no favorable dollar-weighted selection on optional fills the upper endpoint becomes A+max(0,W−L). Show comparison with the equal blend of the two shifted orders using conservative interval subtraction. Deep fills can cancel in that comparison. Report daily counts without quotas.

## Buying a temporary ES versus MES discrepancy

Use [partial one-second data](m3-sources.md) only where both trade closes are observed in that second. Define a run as uninterrupted consecutive paired seconds with the same nonzero sign of ES minus MES within a session. For delays 6 and 12 seconds, grant at most one hindsight entry per run at any observed age at least the delay. Grant convergence to exact parity. Maximum gross contribution from this component alone is $5 times the largest absolute price difference then available. Compare with $1.22, $3.72 and $6.22 round trips. Show zero-delay reference, gaps and a relaxed same-sign endpoint sensitivity ignoring intermediate resets. Report frequency and dollars, include all observed dates. This tests persistence of one dislocation. A fresh dislocation or overshoot is another mechanism.

As a separate check on frozen V15 pilot level contacts, use the existing event clock and fixed preannounced horizon. Price paired delayed entry and scheduled exit, count missing separately. Decompose signed MES movement into ES movement and basis change. Grant the best sign on the latter, even in hindsight. Compare its capacity to pay the ordinary and stressed bill. No unobserved price interpolation. Report exact instrument, time and coverage limitations.

Neither leg observes a live order book. A positive upper endpoint alone supports no trading claim. Keep an independent, standard-library audit of exported evidence and challenge interpretations together after the run.

### Accounting control before passive scoring

On exactly those eligible clocks also price an immediate same-side trade at T open and a common exit at T+15 for $3.72. Separate the cash effect of buying a better price and saving costs on fills from the cash effect of missing that immediate trade when unfilled. Both the opening control and the delayed simulation are hypothetical. Show the same-date variation, with calendar groupings fixed independently of the results.

### Pilot clock before basis scoring

Freeze V15 arm one, 83 pilot events over 20 observed nonroll dates including idle. Use incoming sign, exact t+6 or t+12 entry and prequeued t+600 exit. No substitution for absent prints. Ordinary $3.72 or stressed $6.22. Give hindsight either sign, allow abstention, ignore overlap. Separately report what paying for 20 round trips would require, including the effect of unobserved endpoints.

### Follow-up after the pilot showed positive common movement

The 74 ordinary exact pairs returned positive incoming gross ES dollars. Two dates dominate. Prior V15 first-arrival timing results already compare a ten-minute hold with early exits on the larger, slower archive, including visits that had already crossed. Do not treat that as a replication of the one-second detector. Use the same 83 one-second contacts, at both existing delays. Compute incoming ES returns to the ten-minute deadline using the original continuity and first-available settlement convention, versus the early exit on matched priceable paths. Show exact-pair support, the missing cases, removal of two best dates, and an earliest-first nonoverlap diagnostic that reserves the whole ten minutes before looking at outcomes. Include coverage and disposition of disrupted paths. An unresolved observation stays unknown. This is an explanatory comparison, no model selection and no recommendation of an unprotected trade.

As a separate measurement control, reprice those same 83 frozen decisions on the alternate M2 snapshot source using the same execution convention at both delays. Summarize outcomes by the original known and missing endpoint status. Keep the controls separate. Never replace an unavailable pilot outcome.

### Risk check after observing the pilot recovery

For the two ES exits just compared, record maximum observed adverse movement from delayed entry to actual exit inclusive, charge one round trip and compare with the original $120 planned risk. Report winners that recovered, deficits, worst losses and absent seconds. These observed maxima are lower bounds on intratrade risk. On the pre-reserved nonoverlap subset also measure worst session equity from settled plus open net against the $300 budget and resample complete dates including idle 5,000 times with seed 4017 to measure uncertainty on mean daily net and paired differences. Neither threshold is a new exit. No payout or cutoff search.

### Repeat the detector on other dates before seeing their outcomes

Use the other two [short ES tick archives](m3-sources.md) with actual trades. First sample is ES.n.0 TBBO Dec 1–8 2023, second is ES.zip July 1–17 2026. Keep them separate. Prior research inspected these dates and market data. Neither is an untouched holdout. They do not overlap the initial March–April one-second pilot. Use the [V15 calendar and original one-second detector](m15-cadence-plan.md) with the same quality checks, partial dates, roll and holiday rules. Take the last ES trade in each completed UTC second, in file order with the provider receipt stamp for TBBO and available event stamp for July. Omit seconds contaminated by locked or crossed quotes, carry nothing forward and report gaps. Check clock correspondence to the prior ES archive without using any price comparison to select trades.

The primary analysis reserves a full 600 seconds starting with the earliest available first visit, breaking ties by the original direction field. Record the other visits in a secondary all-visits comparison. At the same six and twelve second delays, with the same costs and interruption rules, compare the early exit with the ten-minute deadline using one MES-equivalent on ES marks. Report number and coverage, gross, net, net excluding two strongest dates, and the paired difference by first crossing. A repetition of the favorable pilot requires positive absolute ten-minute net and improvement over early exit in both delay scenarios for each sample separately. No averaging away a failed archive. Missing valuations stay unknown. Fixed exposure has no protective stop. Do not retrain, select filters, adjust thresholds, or treat the tick file quotes as MES fills.
