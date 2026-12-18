# Model 6 · ES and MES at the same seconds

The **engine stayed flat** on 223 contacts across 19 partial sessions in March and April 2026. Its highest calibrated estimate was −$0.35 for one MES. There were no engine trades to reprice.

Forcing the highest-ranked plan produced 15 closes. The ES proxy earned $46.70, but the one close with no MES prices contributed $38.78. **On the 14 comparable positions, the ES proxy earned $7.92 and the MES marks earned $0.42.** The change due to missing coverage exceeded the change from substituting prices. With so few observations, neither figure establishes a reliable edge.

## Same positions, different prices

The [seconds replay](../tools/m6_seconds.py) scores the separate one-second ES contacts using the January 1, 2026 [model](m6-learn.md) fit through December 31, 2025. It runs the [ordinary account rules](m6-plan.md) independently for each policy. It then looks up the MES trade close at the exact session date and ending second of each ES entry and exit. A missing leg removes that close from **both** matched columns. No nearby price substitutes for a missing second.

All dollar columns use the same one-MES multiplier of $5 per point, with $3.72 deducted once per closed round trip. The signed change is matched MES net minus matched ES net. A dash means no comparable position.

| Policy | Attempts | Closed | Both MES marks | All ES net | Matched ES net | Matched MES net | Change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Engine | 0 | 0 | 0 | $0.00 | — | — | — |
| Rank | 176 | 15 | 14 | $46.70 | $7.92 | $0.42 | −$7.50 |
| Fast | 55 | 55 | 53 | −$533.35 | −$565.91 | −$572.16 | −$6.25 |
| Ridge | 26 | 3 | 3 | $8.84 | $8.84 | $6.34 | −$2.50 |
| Trees | 0 | 0 | 0 | $0.00 | — | — | — |
| Touch | 55 | 55 | 52 | −$488.35 | −$429.69 | −$424.69 | +$5.00 |
| Delay | 55 | 55 | 53 | −$672.10 | −$679.66 | −$695.91 | −$16.25 |
| Reject | 114 | 47 | 45 | −$552.34 | −$554.90 | −$564.90 | −$10.00 |
| Sweep | 144 | 38 | 37 | −$207.61 | −$196.39 | −$198.89 | −$2.50 |
| Break | 132 | 44 | 41 | −$143.68 | −$142.52 | −$148.77 | −$6.25 |
| Retest | 176 | 15 | 14 | $46.70 | $7.92 | $0.42 | −$7.50 |

Rank chose Retest on all 176 attempts. Of these, 160 watches expired and one cancelled. Their identical results count as one observation of this behavior. Fast chose Touch 48 times and Delay seven times. The largest absolute per-position change for Fast was $13.75. These policies share observations and positions. Do not add their totals. No ES attempt remained unresolved.

## Coverage and limits

The [paired archive](m3-sources.md) contains 23 partial session dates from March 9 through April 16 after removing expiration week. The study calendar excludes April 3. Restricting to ending seconds before 82,800 leaves 425,244 ES marks across 22 dates. The normal roll screen removes March 12 and 13. MES has a same-second close on 335,521 of the remaining 385,246 ES seconds. April 16 has only a short evening fragment and no qualifying contact.

This is a separate replay on a different observation clock. The dates overlap the main study. All selection, trigger, stop, exit and account decisions use the ES path. MES prices affect only the two valuation marks. A MES stop might have triggered at a different time. Unknown contract months, partial coverage and missing transactions limit the comparison. One-second closes give no assurance of an executable quote, order sequence or actual fill. See the [order book check](m6-data.md) for spread evidence.

## Reproduce the comparison

Use the private project environment with the research and archive extras, paired arrays, original context data and locally trained January model. The first command creates or rebuilds the private seconds panel. Omit it if the panel is already present.

```sh
python -m quant.m6_panel --years seconds
python -m tools.m6_seconds
```

The tool verifies the local model against its fit manifest, checks dates and predictor names, and checks tape counts against the panel build. It requires the recorded ES contact and closed-position marks to agree with the source at their exact clocks. It reconciles gross and net values before comparing MES. The JSON includes missing-leg counts and marks unmatched dollar comparisons as null.
