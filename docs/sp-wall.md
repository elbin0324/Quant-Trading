# Read SPY call and put walls

A wall is the strike with the largest positive weight on one side of the **observed** chain. The report ranks calls and puts separately by open interest (OI) and by unsigned dollar gamma. It reads local files, makes no broker connection and places no orders.

## Run the report

Use the research dependencies and the paired files from the [SPY option recorder](spy-options-ibkr.md). For `data/chain.csv`, keep `data/chain.audit.json` beside it. The same rule applies to a previous capture. Choose a fresh output directory for each run.

```sh
python -m pip install -e ".[research]"
python -m quant.sp_wall data/chain.csv --out runs/wall
python -m quant.sp_wall data/chain.csv --previous data/prior.csv --out runs/change
```

Run within 60 seconds of the latest capture's `asof` time. The machine clock must be synchronized. For a saved capture, supply the observation clock explicitly, including a UTC offset. The following example assumes a capture completed at 16:00 UTC on 25 November 2026.

```sh
python -m quant.sp_wall data/chain.csv --out runs/replay --as-of 2026-11-25T16:00:05Z
```

The terminal and JSON label this mode `replay`. The same 60-second age limit applies at the supplied clock. The previous capture can be from an earlier session and must finish before or at the start of the latest capture. Check both dates before interpreting a comparison.

## Read the current table

- **Used** counts usable contracts over selected listings on that side. Missing OI excludes a contract from both measures. Missing gamma still allows OI. A reported zero counts as an observation.
- **Total** sums across selected expiries. OI is in contracts. Dollar gamma estimates the change in dollar delta for a 1% move in SPY. Each contract series contributes `reported gamma × OI × 100 × spot² × 0.01`. The calculation uses IBKR's model gamma per dollar per share and the latest SPY trade at capture. It never fits gamma from IV.
- **Peak share** divides the largest strike total by the side's total for that measure. All tied leaders appear. A zero total or no observations gives no wall. A 100% share with just one observed strike conveys little about concentration in the broader market.

Check coverage first. A missing counterpart, a missing quote or a narrow strike band can change the ranking. Even a complete response covers only the selected listings. The recorder samples contracts in batches. The report excludes gamma if the model's underlying price is unavailable or differs from the capture spot by more than 1%. This screening threshold limits large price mismatches and cannot make the quotes simultaneous. Review `gamma_excluded_model_spot` separately from the source's coverage status.

**Both long calls and long puts have positive gamma.** Public OI reveals neither dealer positioning nor actual hedges. Its effective date is unknown. A receipt or change in reported OI cannot establish when a position opened or closed. The report offers no evidence of forced buying, selling, support or resistance. See [options data limitations](sp-options-data.md).

## Compare two observations

Only contracts with the same expiry, right, strike and IBKR ID, usable at both observations for the given measure, enter a comparison. The OI and gamma comparisons can therefore have different samples. A new expiry or a missing quote can change the current table without producing a matched move.

The OI row shows the previous and current wall. The gamma row has a middle step. For example, the synthetic path `100 -> 101 -> 100` means the following.

1. The previous gamma wall was at USD 100.
2. Using the new reported gamma and spot with the previous OI moves the largest weight to USD 101.
3. Substituting the new OI brings the largest weight back to USD 100.

The middle step isolates recalculation on the same OI. It combines any changes in time, volatility, spot and the broker's model. The final step measures the effect of updated OI at today's valuation. This decomposition depends on that order. `OI changed` counts matched listings whose reported contract count changed.

| Output | How to use it |
| --- | --- |
| `wall.json` | Check capture metadata, observed counts, totals, peak shares and wall strikes. Each optional `comparison` reports previous-only, current-only and matched counts. `shift_usd` is the matched strike difference in USD, null without two unique positive leaders. For gamma, `revaluation_usd` and `oi_update_usd` sum to the change in matched exposure. |
| `strikes.csv` | One row per current side, strike and measure. `distance_pct` is the signed percentage above or below spot. `share` is a fraction of the side total. Compare `previous_matched` and `current_matched` using `repriced_matched` as the intermediate gamma step. Blank amounts indicate unavailable data. |

## Input checks

Each CSV must agree with its audit on listings, field availability, counts, spot and observation time. The report rejects mixed, duplicated, expired, future or out-of-session observations, invalid numbers and captures without OI. The supported price range for spot and strikes starts at USD 0.001 and ends below USD 10,000.

A reported measurement must have live status and a valid receipt time. At capture, the SPY trade may be at most 30 seconds old with up to two seconds of clock skew ahead. Model data must be at most 60 seconds old. These checks cannot authenticate file contents or establish the age of OI at the clearinghouse.

Run `python -m unittest tests.test_sp_wall` to verify the report against synthetic captures generated by the recorder's file writer.
