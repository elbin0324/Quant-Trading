# V23 · Can the response choose a profitable side?

The [plan](m23-plan.md) fixes both the market rule and a separate veto. The [statistics](../quant/m23_stats.py) distinguish the forecasts, paired opportunities and funded accounts. All outcomes use sampled ES prices with the MES multiplier.

## What did the model predict?

`forecast` uses every resolved decision with a priced ordinary six-second trailing outcome on the prescribed side and an earlier-year fit. It measures gross dollars before costs. Compare squared forecast errors with the previous years' training average and a forecast of zero. For `normalized_mse`, divide each squared error by (1.25 × r)² before averaging, where r is that decision's stop in ticks. The training target is in dollars. Missing outcomes and missing fits can overlap.

## What did the rule and veto earn per signal?

`directions` counts every resolved opportunity and every veto at both delays. The veto retains forecasts over $3.72 and keeps the same decisions in the $6.22 scenario. Outcome comparisons require prices on both the prescribed and opposite side. `paired_gaps` flags how many pairs rely on a recovery price on either side. Each side has its own exit path. The mean net difference `margin` measures the combined effect of direction and the resulting exits.

* `rule_net` and `mirror_net` are mean dollars per pair. `learned_net` assigns zero to declined opportunities with the same denominator.
* `kept_net` and `rejected_net` are conditional means on each subset. `avoided_losses` and `missed_gains` are **total** dollars on declines. Their difference divided by the paired count equals `learned_net` minus `rule_net`.
* Read the pre-open, opening, follow, fade and yearly splits as descriptions. The same decision appears once per partition. The response side uses the observed movement up to confirmation. Only movement after simulated entry earns a return.

These opportunities can overlap or exceed available capital. A veto may reduce losses simply by reducing exposure. Its conditional mean and the cash benchmark reveal whether retained trades earned money.

## What happened with capital limits?

`full_dynamic` enters the prescribed direction and trails. Its primary references are cash, the learned veto (`base_dynamic`), the same entry with fixed exits (`full_static`), and the opposite side (`mirror_dynamic`). The last three have their own continuously funded histories. Routing and occupancy may diverge. Two losing accounts near the equity floor can show a small difference because both stop accepting trades. Check the unfunded pairs and actual trading dates as well.

The [V21 paired month method](m21-stats.md) applies with 20,000 draws and seed 23023. The eight comparisons at both delays share the same month draws. A missing required funded path withholds the entire primary family of lower limits. A constant comparison cannot pass. The separate `matched` family changes exits on original position IDs and quantities, with no re-admission. A replacement can create overlapping positions.

All scheduled dates count toward daily averages, including abstentions. `recent_daily` and `recent_mean_entries` use all scheduled dates from 2025 including those after capital constraints bind. Removing the best two dates or best year keeps the other entries unchanged. The reused history, fitted models, dependence between months, feed interruptions and simulated fills limit any inference.

Run `python -m unittest tests.test_m23_stats` with the research dependencies.
