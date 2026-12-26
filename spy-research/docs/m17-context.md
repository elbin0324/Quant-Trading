# V17 · Which market signals drove the forecast?

**The model used seven ETFs at 12,617 of 14,566 eligible cash clocks.** It used the ES forecast alone at the other 1,949. Only one of the 463 approvals came from that fallback. The projected gains depended heavily on the difference between consumer discretionary and consumer staples. The direction of that contribution changed over time.

[Plan](m17-plan.md) · [ETF inputs](../artifacts/model17/breadth.csv.gz) · [Coverage](../artifacts/model17/breadth.json) · [Forecast components](../artifacts/model17/breadth-explain.json) · [Annual models](m17-learn.md)

## Inputs at a decision

At a 10:30 Eastern decision the measurement interval runs from 10:14 to 10:29. Every subsequent half-hour through 15:30 uses the same 15-minute lookback ending one minute before the decision. ES uses these same two sample times for its lagged move. Compute each fund’s fractional return as end price divided by start price minus one. All four inputs are clipped to [−4, 4].

* **Relative sector return** is the equal-weight mean return of XLK, XLF, XLP and XLY minus SPY, scaled by 500. Those sectors represent technology, financials, consumer staples and consumer discretionary.
* **Sector agreement** is the mean of the four sector return signs, counting an unchanged sector as zero. It ranges from −1 to +1.
* **Discretionary minus staples** is 500 times the return of XLY minus the return of XLP.
* **High yield minus Treasuries** is 500 times the return of HYG minus the return of TLT. It combines credit exposure with differing sensitivities to interest rates.

In the three spreads a 20 basis point difference is one unit. These four sectors are a limited sample of US equities. We excluded individual stocks and thinly traded XTN before fitting.

## What the forecasts contained

For a given approval, multiply each signed input by its directional coefficient, the selected side and the planned risk scale of $5 per stop point. The common component uses each input’s absolute value less its training mean magnitude, the common coefficient and the same dollar scale. Include the common intercept with ES. When data are unavailable, use the ES-only fit for that observation and assign zero to every ETF contribution.

| Mean forecast dollars per proposal | Common | Selected direction | Gross | Gross since 2025 |
|---|---:|---:|---:|---:|
| ES inputs and intercept | −0.13 | −0.31 | −0.44 | +2.33 |
| Relative sector return | +0.002 | −0.005 | −0.004 | −0.08 |
| Sector agreement | +0.09 | +0.28 | +0.36 | −0.14 |
| Discretionary minus staples | +1.00 | +3.20 | +4.20 | +1.54 |
| High yield minus Treasuries | −0.28 | +2.09 | +1.80 | +1.27 |
| **Total** | **+0.67** | **+5.24** | **+5.92** | **+4.93** |

These are averages before account routing, rounded separately. They reconstruct the estimates on the selected side. Measuring predictive gain requires the separate paired comparison with a refitted ES model. The 463 proposals averaged only $2.34 in realized gross against a $3.72 ordinary round trip.

In 2022 alone the model approved 282 proposals. From 2025 onward there were 42 on 30 dates, all at the 20-point stop cap. In that recent group the discretionary spread contributed +$2.13 to the common estimate and **−$0.59** to the selected direction. A volatile market can raise admission through both wider ETF spreads and the conversion back to dollars at wider stops. The contribution to a forecast does not establish that a sector move predicts a profitable trade.

## Data checks and limitations

The [M2 archive](m2-tape.md) supplied 346 labeled weekly files. Six had no labels, so no ETF columns were inferred for those files. On 1,710 dates the extraction matched all **13,290,075** regular-hours observations from 09:30 inclusive to 16:00 exclusive on second, ES price and NQ price. The parser kept the first acceptable occurrence at each second. It discarded seven duplicate cash timestamps.

For each endpoint take the last capture at or before the requested time, at most six seconds earlier. Every ETF must have changed price less than 60 seconds before that endpoint. Treat prices outside the open interval (1, 2000) as missing. A capture gap over ten seconds, missing mark, jump above 0.5% or 180 seconds without a price change breaks continuity. A fresh change must follow a reset and both endpoints must belong to one continuous segment. These checks cannot identify exchange update times. A fund can trade without changing price.

| Cash sample | Eligible ES clocks | Complete ETF context | ES fallback |
|---|---:|---:|---:|
| 2020 seed | 1,958 | 1,766 | 192 |
| 2021 | 2,407 | 1,908 | 499 |
| 2022 | 2,527 | 2,437 | 90 |
| 2023 | 2,419 | 2,266 | 153 |
| 2024 | 2,507 | 2,268 | 239 |
| 2025 | 2,420 | 1,994 | 426 |
| 2026 through Dec 11 | 2,286 | 1,744 | 542 |
| **Evaluation** | **14,566** | **12,617** | **1,949** |

Among the 1,949 fallbacks, 219 lacked a timed endpoint, 1,414 had stale or unavailable prices and 316 had an interruption between otherwise usable endpoints. Availability ranged from 96.4% in 2022 to 76.3% in 2026. Recent changes may reflect coverage as well as changing markets.

The table of inputs contains every scheduled cash clock before the ES screens. Join by date and session second `s`. Only the four inputs enter training, set to zero if unavailable. Audit fields include `c_ok`, the captured endpoint seconds `c_start` and `c_end`, and the greatest age of any component at each requested endpoint, capped at 180 seconds. A value of −1 records an unavailable clock or age.

## Reproduction

With the research dependencies installed, run `python -m unittest tests.test_m17_context` and `python -m tools.m17_context` to check the published grid, bounds, endpoint alignment and coverage. With the original archive and M2 session files, `python -m tools.m17_context --archive data/tos.zip` rebuilds the two coverage files after the ES clock files are available. Removing all observations after each embargo gave identical inputs and audit fields on 154 clocks across 14 dates, the first and last dates with available inputs each year.

After fitting, run `python -m tools.m17_context --explain` to trace every approval to the [saved coefficients](../artifacts/model17/fits.json) and regenerate the component table. A later weekly CSV uses `quant.m17_context.fresh_day(day, raw, csv_path)` with its matching five-column M2 session.
