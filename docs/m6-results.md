# Model 6 · Why the account stayed in cash

**Keep trading disabled.** The model forecast no positive plan on 34,939 eligible first contacts from January 2025 through December 11, 2026. It left the simulated USD 30,000 untouched. It had already failed the development and validation requirements in the [original plan](m6-plan.md). Earlier projects used these dates, so this is retrospective research.

[Interactive replay](../artifacts/model6/report.html) · [Inspect a forecast](m6-predict.md) · [Reproduce the study](m6-run.md) · [Decision recorded before the final comparison](m6-selection.json)

## The decision the system actually made

Each time ES entered a qualifying price band, the engine compared six complete plans for one simulated MES contract. It could fade immediately, wait 30 seconds, wait for rejection, fade a sweep and recovery, follow a sustained break, or follow a successful retest. Each plan had a trigger, stop and deadline. The last three also had dedicated profit targets. The account could reserve one watch at a time, enter at most three times per session or stay in cash.

The [learner](m6-learn.md) predicted **net dollars at first contact**. An expired watch paid zero. A completed position paid five dollars per ES point less $3.72. Ridge regression and randomized trees updated prior plan averages. Only forecasts made on earlier unseen dates could determine how much weight to give each learner. Refits used earlier sessions every January and July, starting in July 2020. The first six months of predictions supplied calibration history.

| Period | Eligible contacts | Positive best forecasts | Engine closes | Forced closes | Forced net |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development 2021–23 | 48,410 | 1 | 0 | 1,884 | −$6,872.23 |
| Validation 2024 | 15,675 | 0 | 0 | 627 | −$2,662.44 |
| Final comparison 2025–26 | 34,939 | 0 | 0 | 1,253 | −$5,408.66 |

The only positive forecast led to a retest watch on February 24, 2023. Its entry condition never occurred. The best final forecast came at **14:40:26 Eastern on July 29, 2026** when ES touched a five-minute swing high at a mark of 7,449.25. Rejection ranked first at −$0.24 and retest second at −$0.43. Those are estimates per watch, including the possibility of no entry. Both lost to cash at zero. The [offline examples](m6-predict.md) reproduce all six scores for each case.

## The ranking mostly measured how often a trade would happen

If an entry loses $4 on average, a plan that fills one time in ten loses about $0.40 per opportunity. It will beat a plan that fills every time and loses $1 per fill. The first plan ranks higher while losing more each time it trades.

That effect dominated this experiment. Retest ranked first on **34,938 of 34,939** final contacts. Allowing each plan to run independently, retest would fill on 3,547. Forcing the learned ranking earned the exact same average as forcing the historical plan means, −$0.463 per contact before account limits. With cash allowed both chose cash every time. The [forecast comparisons](../artifacts/model6/final-accuracy.json) show little extra economic value from the learned adjustments.

The [development diagnostic](m6-participation.md) found that the highest-scoring quarter of each conditional plan filled less often than its lowest quarter. Some scores did distinguish better from worse trades. The strongest retest quarter earned $1.96 gross per fill, leaving $1.76 uncovered per round trip. These are exploratory comparisons of overlapping opportunities.

The account-level **Always rank** comparison submitted 12,988 retest watches. Of those, 11,734 expired, one cancelled and 1,253 closed. It traded 2.59 times per scheduled day with a median hold of 5 minutes 28 seconds. It won 23.1% of the time. It lost $747.50 before costs and paid $4,661.16, finishing at **$24,591.34** with a $5,530.86 maximum closed-equity drawdown. The 95% whole-month bootstrap interval for net per scheduled day was −$14.09 to −$7.94. See the [stop and target analysis](m6-retest.md).

## What the alternatives tell us

Each row has an independent $30,000 account. The stressed case raises round-trip expense to $6.22 and doubles the planned entry and exit delays. The comparison kept all rules fixed after validation. The controls and forced policies are diagnostics.

| Final policy | Ordinary closes | Ordinary net | Both stresses |
| --- | ---: | ---: | ---: |
| Engine | 0 | $0.00 | $0.00 |
| Always rank | 1,253 | −$5,408.66 | −$8,747.41 |
| Uncalibrated ridge, positive only | 623 | −$2,891.31 | −$4,851.31 |
| Immediate fade | 1,294 | −$4,449.93 | −$7,651.18 |
| Wait 30 seconds | 1,294 | −$4,943.68 | −$8,259.93 |
| Rejection | 1,294 | −$5,127.43 | −$8,451.18 |
| Sweep and reclaim | 1,291 | −$5,557.52 | −$8,658.77 |
| Break with trailing stop | 1,295 | −$4,753.65 | −$7,847.40 |
| Retest | 1,253 | −$5,408.66 | −$8,747.41 |

**Did confirmation help?** On the same underlying opportunities, with the same direction, stop rule and deadline, waiting for rejection reduced losses by $2.413 per contact. Lower trading expenses accounted for $2.326. The estimated improvement before costs was $0.087 with a 95% interval from −$0.120 to +$0.312. The [timing study](m6-timing.md) measures overlapping opportunities. The table measures what a single account could take. Waiting changes which later contacts fit into the account.

**Did the overnight session use up the daily budget?** Yes. The session starts at 18:00 Eastern the previous evening. All 1,294 immediate fades and 1,135 of the 1,253 forced ranking fills came from contacts before 09:30. In a [post-study check](../artifacts/model6/sessions.json) I reran the same forecasts on 11,876 contacts from 09:30 through 15:59 Eastern, with later exits allowed. Forced ranking closed 799 positions and lost $3,534.78, or $4.42 per fill. Under both stresses it lost $5,706.03. Lower total losses came with fewer trades. The cash-hours restriction did not establish a profitable strategy.

## Which information was available?

The archive covers 45,774,763 ES observations across 1,668 dates in 2020–26 before exclusions. It supplied 112,358 eligible contacts including the 2020 training year. The 2019 minute history supplies context. The archive lacks comparable 2018–19 intraday paths. The final period has snapshots on 470 of 484 scheduled dates, including 37 roll-window dates excluded by rule. Of the final contacts, 27,330 aligned with a second source and 7,609 lacked that cross-check. See [feed checks](m5-quality.md).

The main clock observes ES irregularly, typically about every three seconds. Signals and stops can fire between minute closes. A six-second entry delay and three-second exit delay use the next eligible observed mark under the [execution rules](m6-exit.md). A fast excursion between samples can be missed. Simulating one MES at ES marks omits MES queue position, spread dynamics, differences between contracts, margin, taxes, interest and liquidation.

The [level map](m3-levels.md) allocates nearby ticks to the strongest reference first. A band normally extends 20% of a typical minute range on each side, rounded to ticks and clipped at stronger zones. References include prior highs and lows, opening ranges, swings, VWAP, estimated value areas, round numbers, projected options levels and simple and exponential averages of 9, 20, 21, 50, 100 and 200 candles where enough complete history exists. Multiple averages count as one family. A fresh approach and a strength threshold limit repeat contacts.

The [input audit](../artifacts/model6/coverage.json) counted 200 numeric inputs. Only 181 varied in 2020–24 and 184 in the final comparison. The 16 constant final fields include reaction and retest measurements that cannot yet vary at first contact. Typical inputs describe the incoming move, partial candle, range compression, relative volume, other markets, volatility and the wick, body, close, pace and penetration of earlier visits. There were earlier visits at 28,969 final contacts, observed prior volume at 28,790 and a moving average in the zone at 16,187. Intraday VIX passed the activity check at 20,576 contacts and at none in 2020–22. Prior daily volatility context is separate.

**The main design limitation is when the model commits.** After contact, fixed rules react to subsequent prices. The fitted model cannot reconsider a rejection as the current wick, volume and recovery develop. A useful next experiment would score the same trade at contact and again just before submission, predicting both the chance of entry and the payoff conditional on entry. Compare those decisions under the same exit and capital rules on new observations. This result gives no reason to lower the threshold just to generate activity.

## Did put walls or prior extremes help?

Five-minute SPY maps were present at 5,282 final contacts, including only 447 in 2026. The model can follow changes at a fixed put strike on 5,152 of them. The maps reprice lagged open interest and implied volatility using observed spot and time. They cannot reveal whether dealers are short gamma or whether new puts were opened intraday.

The [separate level experiment](m6-levels.md) fixed a downside put wall at 09:45 and matched it to another strike before observing the visits. It compared 201 dates including only 15 in 2026. Immediate fades lost $630.67 on 61 put wall trades and $608.35 on 55 matched-strike trades. Both lost $403.75 gross. The 95% interval for the difference per scheduled day was −$1.96 to +$1.99. The [fixed-strike comparison](../artifacts/model6/final-controls.json) found 54 trades with a rising estimate and seven with a flat or falling estimate. They lost $10.50 and $9.08 per trade respectively. The smaller group is too sparse to establish a difference.

Prior cash extremes lost $1,779.79 on 257 trades versus $1,606.46 on 243 trades at shifted levels. The paired interval was −$3.62 to +$2.91 per scheduled day. Neither comparison supports an automatic fade. Other entries and true signed exposure remain open questions.

## How much confidence should we place in the simulation?

The [separate seconds study](m6-seconds.md) found 223 contacts on 19 of 22 partial dates. On the 14 comparable forced trades, ES marks earned $7.92 and same-second MES closes earned $0.42. One unmatched trade accounted for another $38.78 in the ES result. The [order book study](m6-data.md) found that after waiting six seconds, measured ES imbalance was followed by just 0.0086 ticks over the next second in one short sample, against 1.1633 ticks of displayed two-sided spread cost. Neither study establishes executable MES fills.

Independent replay matched 657,421 attempted decisions across 15 policies, four execution assumptions and three evaluation periods. The path check found no differences in 1,356,038 path comparisons. A truncated-history check reproduced 659 contacts, 28 controls and 52 menu items at 187 cutoffs across nine selected sessions. All 99,024 portable forecasts reproduced the original rankings and cash decisions. These checks can identify implementation errors. They cannot authenticate source timestamps, establish outcome independence or prove an edge.
