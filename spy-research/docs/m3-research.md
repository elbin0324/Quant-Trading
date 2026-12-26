# Model 3 • What does a level remember?

**A repeated bounce is worth testing. A profitable trade requires enough movement after the signal to pay for entry and exit.** The studies below support separating those questions. None establishes a profitable rule for sampled E-mini S&P 500 (ES) prices with Micro E-mini (MES) costs. The comparisons proposed here are research questions. The [Model 2 results](m2-results.md) explain why the distinction matters.

## Can a prior test predict the next one?

[Garzarelli et al. (2014), Table 1 and Figure 6](https://www.nature.com/articles/srep04487.pdf) found that bounce probability rose with the number of prior bounces in nine London stocks in 2002. The association weakened at coarser sampling intervals. They measured both time away and maximum departure in ticks between visits. Their distributions describe past paths. Whether a *larger* departure improves the next forecast after controlling for count remains open.

[Chung and Bellotti (2021), sections 2–4](https://arxiv.org/pdf/2101.07410) found a similar count effect on 2018 minute prices for EUR/USD, Lloyds and Brent. Evidence for decay varied by asset and lookback. They conditioned on price exiting a band and set its width using the entire series. They also showed that widening the band can inflate bounce rates. In a replay, estimate width only from earlier prices and freeze it before contact.

[Osler (2000), Tables 8, 11 and 12](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf) found 15-minute trend interruptions at 60.8% of published currency level hits versus 56.2% for artificial levels. Agreement across firms added little. Published strength ratings ranked levels poorly. Even artificial levels exceeded 50%, making a coin flip a weak benchmark.

In the [abstract](https://api.crossref.org/works/10.37256/cm.6620258482) of a [multi-asset study](https://doi.org/10.37256/cm.6620258482), Martyushev et al. (2025) report longer lifetimes for high-volume zones. The method combines volume, spreads, volatility and interpolation. The abstract leaves the incremental value of volume at an individual visit unresolved. A zone that survives longer also has more time to accumulate volume. Compare equal observation windows.

**Test prior strength directly.** Count a new visit only after price clearly departs. Keep failed tests and breaks in the history. For each completed visit record penetration, time outside, speed of recovery, subsequent departure relative to volatility and volume relative to earlier sessions at the same time. Stop measuring before the next visit. Compare forecasts using count and age alone with forecasts adding path, then volume, on identical events. Match comparison levels by distance, clock, volatility and roundness. Track unresolved visits and compare both bounce frequency and delayed net dollars.

## What can a candle establish?

[Osler’s currency order study](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf) found take-profits clustered at round numbers and stops just beyond them. [Her follow-up](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf) found acceleration near stop clusters. Both rejection and continuation are plausible. Call a breach and return a *sweep* only as a description of price. A wick cannot identify whose orders traded or why. Compare a quick reclaim against sustained trading beyond the level followed by a retest from outside.

[Fock, Klein and Zwergel (2005)](https://doi.org/10.3905/jod.2005.580514) report in their [abstract](https://openalex.org/works/W2004068247) that the candlestick patterns tested in intraday DAX and Bund futures lacked predictive power. Test whether wick, body and close location improve a forecast already using the level and approach path. Two bars with identical highs and lows can hit opposite exits first. Use observed sequencing where possible and stress ambiguous fills.

In 50 US stocks, [Cont, Kukanov and Stoikov](https://arxiv.org/pdf/1011.6402) linked simultaneous price changes more reliably to order book imbalance than trade volume. The [CFTC and SEC staff report, pp. 2–3](https://www.sec.gov/files/marketevents-report.pdf) documented intense ES trading while resting buy depth collapsed on May 6, 2010. This extreme case shows why high volume alone cannot identify absorption. Treat changes in a sampled cumulative counter as activity, check resets and gaps, and preserve missingness.

## Do moving averages or option strikes add information?

[Odders-White and Kavajecz, working paper abstract](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=315660) associate support and resistance with peaks in displayed depth and moving average forecasts with the relative location of depth. Overlapping averages share prices. Count one encounter, record the averages’ spacing, slopes and distance from a static level, then test whether overlap adds value beyond trend and volatility. Reconstruct each average at each prior visit from bars closed by then. Applying today's average to yesterday's path rewrites the history.

[Golez and Jackwerth, section IV.A](https://www.uni-konstanz.de/FuF/wiwi/workingpaperseries/WP_Jackwerth-Golez-12-10.pdf) found S&P 500 futures settled near strikes more frequently on serial futures option expiration Fridays than on surrounding days. That result concerns settlement in a particular contract. Extending it to intraday ES using [lagged SPY chains](sp-chains.md) requires a separate test.

[Barbon and Buraschi, abstract](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3725454) link estimated positive dealer gamma to intraday reversal and negative gamma to momentum, particularly in illiquid stocks. [Open interest](https://www.optionseducation.org/referencelibrary/faq/general-information) reveals neither dealer side nor signed gamma. On common observations compare a basis-adjusted strike map against ordinary round levels, raw open interest and no map. Report coverage separately. Repricing alone can move a concentration peak.

## Can better exits preserve an edge?

Suppose a one-point target beats a one-point stop 60% of the time. With fills at those prices, that earns just 0.2 points or USD 1 per MES contract on average before costs. At Model 2’s assumed USD 3.72 round trip the trade loses USD 2.72 on average. A bounce statistic is a further step away from a trade because the move can end before entry.

[Leung and Zhang, sections 4–5](https://arxiv.org/pdf/1701.03960) derive a profit-taking threshold alongside a trailing stop under specified price dynamics. Their example depends on volatility, mean reversion and costs. It supplies no universal reward-to-risk ratio. Compare a fixed exit with a target near the next pre-existing obstacle and a stop beyond invalidation. Test a trail separately on identical entries, tighten only after observed progress and allow for slippage beyond the stop. Then rerun portfolio limits because different exits change later opportunities.

Execution can reverse the conclusion. [Boyarchenko, Larsen and Whelan, Table IX](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr917.pdf) report a Sharpe ratio of 1.10 at midpoints and −0.54 crossing the spread for a 02:00–03:00 Eastern ES long during 2004–20. Test cash and overnight sessions separately. [Sampled last prices](m2-tape.md) cannot establish executable MES quotes.

[Park and Irwin](https://ageconsearch.umn.edu/record/14771/files/rr050004.pdf) found earlier aggregate profits faded in a later test of daily rules including moving averages across 12 US futures markets. [Bailey et al.](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf) explain how trial count affects selection. Log every variant, freeze choices before evaluation, compare daily net including idle dates and stress costs and delay. Previously examined years remain exploratory. Reserve genuinely new observations for confirmation.
