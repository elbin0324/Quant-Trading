# V26 · What does a negative NQ volume balance measure?

[Boyarchenko, Larsen and Whelan, *The Overnight Drift*, New York Fed Staff Report 917, revised August 2022](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr917.pdf) define signed volume as buy contracts less sell contracts in equation 3. Equation 6 divides by total traded volume to obtain relative signed volume, or RSV. They study ES order imbalance from 15:15 to 16:15 Eastern as a proxy for liquidity providers' inventory.

Their Table IX reports the following historical Sharpe ratios after crossing the quoted spread, for January 2004 through December 2020.

| Exposure | Window, Eastern | Reported Sharpe |
|---|---|---:|
| Long every session | 02:00–03:00 | −0.54 |
| Long every session | 01:30–03:30 | 0.26 |
| Long following negative closing ES RSV | 01:30–03:30 | 1.10 |

The [V26 experiment](m26-plan.md) uses the two-hour interval and **NQ** classified contract volumes. Historical signed ES volume is unavailable here. The proxy changes the index, data source and sample period. Our protective stop, delayed prices, simulated charges and admission limits also differ from the published strategy. A result here cannot identify the inventory of a particular class of trader.

## Data checks

The [event builder](../quant/m26_events.py) requires a complete preceding hour of 60 classified minute records and rejects estimated-flow minutes. These checks do not guarantee every contract was classified. For volume V, buys B and sells S, the residual `U = V − B − S` bounds how far the recorded difference could move. All classifications of that residual put the difference in `[B − S − U, B − S + U]`. The diagnostic flags a potentially changed instruction when this interval contains zero and a strictly negative value. The actual rule always uses the observed `B − S`.

The [pressure audit](../quant/m26_pressure.py) separates two associations.

* Agreement during the previous hour compares the NQ selling fraction `(S − B)/V` with the contemporaneous ES percentage decline. It reports strict sign matches among pairs of nonzero observations. Even perfect agreement between those series would leave ES aggressor direction unobserved.
* Predictive association compares that NQ selling fraction with the later two-hour ES fractional return. A positive correlation favors stronger rebounds after heavier selling. All dated observations with an uninterrupted endpoint contribute, including those on which the rule abstains. Interruptions are counted separately. The reference prices precede simulated latency, stop and cost effects.

Uncertainty for the Pearson correlation uses 20,000 whole-month resamples with replacement, seed 26026, retaining each selected month's observed pairs. The 2.5th and 97.5th percentiles describe this association alone. The separate portfolio test includes the planned account comparisons.

The geography check converts 08:00 London local time to Eastern time for each date. The US and UK change clocks on different Sundays. The London reference can therefore fall at 03:00 inside the interval or at 04:00 after it. These groups are descriptive and do not assert an exchange opened on a given holiday. The risk check counts each negative-flow date on which one contract's stop distance plus costs fits $120 or $240, independently of the evolving account balance. Neither check affects entries.

## Evidence in the available sample

The 930 qualifying evaluation clocks ran from January 4, 2021 to April 30, 2026. The source switches to estimated NQ flow later in 2026. The rule selected 524 dates. Thirteen hours contained residual volume. The bounds above could change three decisions, all on dates the recorded rule skipped.

* NQ selling and the prior ES price decline had correlation +0.246. Their signs agreed on 571 of 925 dates with nonzero readings, or 61.7%.
* The later ES reference interval was uninterrupted on 902 dates. The 506 selected dates averaged −0.669 basis points, compared with −0.331 on 396 unselected dates. The 28 missing references remain outside this price comparison. The account simulation handles interrupted positions separately.
* The correlation between selling pressure and the later ES return was −0.0126. The 95% whole-month interval ran from −0.0658 to +0.0439 across 64 observed calendar months. Rank correlation was −0.0025.
* The selected mean was negative in every year from 2021 through 2025. The partial 2026 mean was +0.239 basis points across 39 selected pairs. At the ordinary charge, 503 of 524 selected dates fit the single-contract $120 planned risk budget and 521 fit $240.

The weak prior-hour agreement and the later return comparison leave the original signed-ES mechanism unresolved. This NQ proxy did not reproduce the published overnight rebound.

`python -m unittest tests.test_m26_pressure` checks sign conventions, classification bounds, time zones, cost units, missing endpoints and malformed records.
