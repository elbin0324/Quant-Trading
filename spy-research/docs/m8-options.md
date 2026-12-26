# Model 8 · What does a changing SPY strike map measure?

**The archive lets us reprice earlier contracts during the session.** Their open interest and implied volatility stay fixed. Changes in this map come entirely from the passage of time and the latest observed SPY price. The [separate snapshot study](m8-snapshots.md) asks how much refreshed volatility and open interest change that estimate.

The [price detector](m8-panel.md) runs without SPY strikes. It freezes the ES level and waits for a qualifying reaction on every date, even if no chain exists. The [forecast comparison](m8-plan.md) then asks whether these optional measurements improve a forecast at exactly the same decision. The comparison isolates the contribution of SPY chains. The underlying reaction forecast already contains volatility indexes.

## What was available by each decision?

1. Start with the [2014–25 archive](sp-chains.md) and the [Marilux November 2026 sample](v1-chains.md). Require the two immediately preceding scheduled full SPY sessions and a complete prior SPY close. Skip shortened dates. An absent book prevents the calculation. A daily observation date does not prove a first receipt time or an unrevised vintage.
2. Use [the same chain screen](../quant/sp_gamma.py) as the earlier studies. Keep expirations from 0 through 30 calendar days and strikes within 7% of the preceding close. Require valid open interest on both sides. Use the prior out-of-the-money implied volatility, interpolated within each expiry, with the existing coverage checks. The earlier book supplies a matching check. Neither the current day's chain nor a same-day change in inventory enters.
3. At five-minute boundaries from 09:35 through 15:55 Eastern, [Model 3](../quant/m3_context.py) examines the preceding minute of paired [ES and SPY captures](m2-tape.md). It checks continuity, price movement and the stability of ES minus ten times SPY. Project each strike into ES as ten times the strike plus this minute's median basis rounded to the ES tick.
4. Use the final synchronized sample strictly before the boundary, never the nearest observation on either side. The **simulated** map release is two seconds after the boundary. A 09:40:01 trigger can still see the 09:35 map. At 09:40:02 only the 09:40 map qualifies. If that slot is missing, suppress the measurement. End all coverage at 16:00, even for a reaction that began earlier.
5. Compute the change only if the immediately preceding scheduled map is also present. Compare the exact same strikes at both valuations. Hold the current projection and the original ES level fixed in this calculation. A moving basis alone cannot manufacture a revision.

The [rebuild](../tools/m8_options.py) verified all **106,385 clocks on 1,389 dates** against the earlier maps and [Model 6 fixed-strike cache](m6-levels.md). The last observation preceded the boundary by one second on 35,331 clocks, two on 35,512, three on 35,224 and four on 318. These timestamps describe sampled observations. Exchange event and local receipt times are unavailable.

## Three additions to the direction forecast

Calculate gamma for each strike, expiry and right with the [zero-carry approximation](../quant/sp_gamma.py). Time remaining uses 16:00 Eastern on the stated expiry date and a 365-day year. For standard 100-share options, gamma times open interest times SPY squared divided by one million gives estimated dollar gamma in millions for a 1% spot move. Both long calls and long puts have positive gamma. Split estimates into **same day, 1–7 days and 8–30 days** before summing by strike.

Denote the call-plus-put amount at each strike by G and the call-minus-put difference by D. T is total G across strikes and expiries. Use side +1 for a conventional long and −1 for a conventional short. Breaks and retests follow the approach. Sweeps and rejections oppose it. The model can disagree with that direction.

* **Unsigned concentration** adds ten fields. For each expiry group, include the side times log(1 + group G / 1,000), the side times the local share of G, and the imbalance of nearby G above versus below the trigger price. Add an indicator of positive same-day mass. Let W be the larger of 2.5 ES points or twice the contact range scale. The local weight is exp(−u²/2), where u = (projected strike − frozen level) / W. The above/below weight is v × exp(−v²/2), where v = (projected strike − trigger price) / (2W). Divide both weighted sums by T.
* **Call-minus-put convention** adds nine fields. For each group, take summed D divided by T, that quantity times the conventional side, and the locally weighted D divided by T. A positive D means calls outweigh puts under this convention. Reversing the two rights changes the sign without changing unsigned mass. [Open interest cannot identify dealer positions](sp-options-data.md), and the regression learns the direction of association.
* **Five-minute changes** add nine more fields. For each group, compute the changes in local G times side and local D, both divided by the mean of current and prior T. Also compute the change in the group's D/T. These features can inherit short-term momentum from SPY. An improvement would not identify new trades, hedging or the cause of a price change.

[Each block](../quant/m8_options.py) adds a centered correction to its frozen parent's direction forecast. Only mapped observations enter that fit. Changes require consecutive maps. Missing rows leave that forecast unchanged. A previous correction can still change a future rolling entry threshold or account availability, so matched prediction errors and portfolio changes answer different questions.

## Coverage at the actual reaction clocks

The audit independently joined each trigger to the historical release grid. It checked availability, previous-slot eligibility, total call-minus-put share and same-day share against the original Model 3 calculations to absolute tolerance 10⁻¹². Cash counts include all triggers from 09:30 through just before 16:00. One contact can have several qualifying reactions.

| Session year | All triggers | Cash | Mapped | Mapped dates | Positive same-day mass | Two consecutive maps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2020 training | 12,644 | 4,674 | 4,192 | 181 | 2,476 | 4,018 |
| 2021 | 13,723 | 5,737 | 5,034 | 210 | 3,137 | 4,827 |
| 2022 | 18,821 | 6,854 | 6,448 | 230 | 4,266 | 6,194 |
| 2023 | 12,995 | 5,902 | 5,553 | 221 | 5,553 | 5,390 |
| 2024 | 14,254 | 6,375 | 6,082 | 230 | 6,082 | 5,893 |
| 2025 | 16,822 | 6,560 | 5,218 | 188 | 5,218 | 5,042 |
| 2026 through December 11 | 18,920 | 6,524 | 491 | 17 | 491 | 471 |

Across the original release grid 87,679 maps had positive same-day mass. Every map had positive 1–7 and 8–30 day mass. A missing same-day group describes the screened book only. Beginning in 2023 every mapped reaction had same-day exposure, so a later-only comparison within those years has no observations. In 2026 the map covers only 491 of 6,524 cash triggers. Its 17 dates fall short of the [60-date annual requirement](m8-plan.md). An apparent result concentrated in 2025 cannot establish stability through 2026.

## Did a correction help?

**None passed the [predeclared tests](m8-plan.md).** The table compares each addition with its immediate parent in 2025 through December 11, 2026. Negative error changes are better. Net changes compare separate accounts after costs. The matched counts exclude two unresolved outcomes. The direction measure is the squared probability error weighted by absolute movement in risk units. The gross measure is mean squared error of the normalized long payoff.

| Added to the preceding forecast | Matched | Direction error change | 95% interval | Gross error change | Ordinary net change | Stressed net change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Unsigned, relative to reaction | 5,707 | +0.000350 | −0.000026 to +0.000721 | +0.000873 | −$190.95 | −$744.67 |
| Call minus put, relative to unsigned | 5,707 | +0.001161 | −0.000041 to +0.002348 | +0.003144 | +$407.65 | +$225.06 |
| Changes, relative to call minus put | 5,511 | +0.000013 | −0.000308 to +0.000307 | −0.000087 | +$726.43 | +$365.15 |

The intervals resample whole months from the 15 with matched observations. All three include zero. The five-minute changes reduced direction error by 0.000102 on 2,502 morning observations and increased it by 0.000112 on 3,009 observations after 12:30 Eastern. Those are descriptive cuts. There were no covered overnight reactions. In 2021–23 the call-minus-put difference reduced error by 0.000603 with same-day mass and increased it by 0.000669 without. That expiry contrast cannot be repeated on recent data.

The positive account changes do not show more accurate direction calls. For example, adding the five-minute changes altered whether 334 covered signals and 25 uncovered signals cleared the entry screen. Earlier changes can move a later threshold even when that later forecast is identical. That addition also reduced development net by $1,736.64. The [account diagnostics](../quant/m8_account.py) keep these effects separate from forecast errors on the same opportunities.

## Reproduce privately

Use the project's research and archive dependencies. Keep the raw chains, converted inputs, [earlier maps](m6-levels.md) and [Model 8 panels](m8-panel.md) local. The first command builds a fresh private directory at `artifacts/m8_private/option_maps/`. The second reads only identifying and price fields from the main panels and reports the coverage table. A partial run can specify `--years 2020 2021 2022 2023` on the coverage command.

```sh
python -m tools.m8_options
python -m tools.m8_options --coverage
python -m unittest tests.test_m8_options
```
