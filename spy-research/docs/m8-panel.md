# Model 8 · Which level reactions qualify before adding options?

A projected SPY strike could become the main price of an ES zone, move a band's edge, increase a neighboring level's strength or change the distance to the next obstacle. It could also suppress a later contact during the detector's eight-minute exclusion window. Removing option columns after detection would leave these effects in the sample.

The [panel builder](../tools/m8_panel.py) starts every session from the tape. It calls the [Model 6 scanner](../quant/m6_panel.py) with an empty wall map and no comparison menu. It does this on every date, regardless of option coverage. The builder never reads the earlier panels or the private wall caches. It constructs ES levels from completed bars, including volume-weighted levels, and prior-session references. It applies the same [data quality screens](m5-quality.md), approach test and minimum zone strength as Model 6.

## What one row represents

A changed ES mark first enters a qualifying band at session second `s`. A fresh excursion can qualify again later. The detector freezes the contact geometry and volatility scale. A row enters the panel only when a sweep, rejection, accepted break or retest qualifies with at least 1,845 seconds left in that trading segment. A contact can yield several reactions, including a break and its retest. A timer alone cannot qualify. Outcome, order availability and the existence of an options observation play no role in inclusion.

* Contact features use data through `s`. The [reaction measurements](../tools/m6_offers.py) use observations from the contact through `trigger`, inclusive. [Market features](../quant/m7_state.py) and the count of recent signals use the newly generated trigger stream, including all simultaneous signals. Volatility indexes and cross-market observations remain available for forecasting. They cannot select levels or activate a watch.
* The 372 columns follow Model 7. The old SPY wall, option-context and fixed-put columns stay at zero for compatibility. The builder rejects any nonzero values in these fields. These constants carry no information about actual exposure or data coverage. Model 8's separate options study attaches its own observations after detection.
* The two [symmetric paths](m7-exits.md) start at the decision. Normal entry waits six seconds and a barrier exit waits three. The slower path doubles both delays. Gross dollars describe one hypothetical long MES using ES marks. Cancelled and unresolved orders remain in the panel. Reactions can overlap, so adding their outcomes would give a misleading portfolio result.

## Reproduce the private panels

From the repository root, use the research and archive dependencies in `pyproject.toml`. Supply the original ES and peer observations, activity arrays, completed minute bars, prior market observations, release calendar, NQ flow, [lagged Cboe series](../tools/m7_context.py) and separate one-second tape in their original `data/` directories. The commands only read local inputs.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m8_panel --years 2020 2021 2022 2023 --workers 3
python -m tools.m8_panel --years 2024 2025 2026 seconds --workers 3
```

Each run writes private Parquet files in `artifacts/m8_private/`. Use `tools.m8_panel.load([2020, 2021])` to sort by date, trigger, contact and plan. Read `load(["seconds"])` separately. Its dates overlap the main sample and its clock uses one-second ES observations. Keep the [annual fitting and evaluation periods](m8-plan.md) separate.

## Audit against Model 7

The optional comparison requires the original Model 7 panels and the original inventory of `data/m3walls/*.npy` files. It checks equality of every field on complete dates with no wall file. Elsewhere it compares signal identities using date, decision second, contact second and plan. Two rows sharing an identity can still differ in level geometry or features.

```sh
python -m tools.m8_panel --check
```

| Panel | Signals | Dates with signals | Shared identities | Model 8 only | Model 7 only | Exact rows on unmapped dates |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2020 | 12,644 | 196 | 12,480 | 164 | 328 | 522 |
| 2021 | 13,723 | 222 | 13,464 | 259 | 433 | 938 |
| 2022 | 18,821 | 230 | 18,506 | 315 | 604 | 0 |
| 2023 | 12,995 | 221 | 12,643 | 352 | 611 | 0 |
| 2024 | 14,254 | 230 | 13,867 | 387 | 717 | 0 |
| 2025 | 16,822 | 222 | 16,540 | 282 | 508 | 2,709 |
| 2026 through December 11 | 18,920 | 210 | 18,891 | 29 | 81 | 17,182 |
| **Main archive** | **108,179** | **1,531** | **106,391** | **1,788** | **3,282** | **21,351** |
| Separate one-second sample | 242 | 18 | 242 | 0 | 0 | 242 |

The 21,351 identical rows cover 249 main-archive dates with signals. All 18 one-second dates with signals also lacked wall files. Exact equality checks compatibility where the two detectors have the same inputs. It cannot verify the market archive or establish prediction quality.
