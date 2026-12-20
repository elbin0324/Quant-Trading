# V15 · Check the published evidence offline

Run from the extracted ZIP with Python 3.11 or later. These commands use only the standard library. Keep the V14 and V15 artifact directories together.

```sh
python3 -S -m quant.m15_verify artifacts/model15
python3 -S -m quant.m15_verify_cash artifacts/model15
python3 -S -m unittest tests.test_m15_verify
```

**The records reconcile.** The primary model approved no trades. The secondary forecast's 529 approvals are overlapping proposals. The [separate account check](../quant/m15_verify_cash.py) replays the funded orders and accounts for blocked proposals.

## What the independent checks reconstruct

The [main verifier](../quant/m15_verify.py) and its [archive checks](../quant/m15_verify_archive.py) never import the production learner, router or report builders. The verifier reads the SHA-256 manifest and checks each file named in it. It also checks the hashes of the V14 summary, offers and two ledgers against their own manifest.

| Evidence | Recalculation |
|---|---|
| [Timing](m15-timing.md) | Check the 46,537 visits including the training year, raw crossings, prior breaks for retests, sampled price consistency and delayed entry, early exit and deadline clocks. Match 40,618 confirmed evaluation decisions to V14. Recompute ordinary and stressed contact returns, waiting returns and hindsight decomposition. |
| [Levels](m15-levels.md) | Reconstruct displacement, observation geometry, direction, price changes, costs and stop distances on 127,516 watch outcomes from 53,773 pivots. Check the real arm against V14. Keep dormant pivots, remove any pivot with an unknown required payoff and recalculate the principal real-minus-control advantage and its paired whole-month interval. |
| [Learning](m15-learn-plan.md) | Reconstruct first-contact inputs, bounded outcomes and delayed dollar outcomes. Verify six annual fits for each of the four estimates and the [reduced comparison](m15-ablation-plan.md). Regenerate every forecast and decision for 30,188 evaluation visits. Recalculate the crossing accuracy, squared probability errors and selected mean net under both execution scenarios. |
| [Selection](m15-selection.md) | Route V13, V14 and the V14 account without financial limits from the published preferred sides and approval flags. Match submissions, skipped opportunities, the three hindsight reassignments and the contribution of each block to the difference between approval and completed-trade means. |
| [Uncertainty](m15-stats.md) | Recalculate calibration with equal reaction weights and equal half-hour weights. Independently reproduce one- and three-month resampling for precision, net intervals and detectable effects. Check the original observations and summarize all reported sign-refit draws. |
| [Feed](m15-feed.md) | Reprice 1,652 next-minute pairs and the 168 dated ES/MES pairs using relative tick changes. Check the minute-bar flags and identify 4,211 earlier touches. |
| [Cadence](m15-cadence-plan.md) | Apply the 2026 coefficients to 83 one-second and 38 three-second initial visits and to the reobserved paths at those same 38 coarser contacts. Recompute labels, approach returns and exact paired MES changes from the exported prices. |
| Cash | Rebuild the approval gates, account priorities, risk checks, costs, delayed cash flows and final settlements for ten account replays, including the cancellation sensitivities and the reduced model. |

### Why the parameters can be checked without the optimizer

Each objective has a positive quadratic penalty on every coefficient. This makes its minimum unique. For each calendar year the verifier uses earlier rows only. It independently reconstructs the twelve feature values, starting probability, labels and training masks. For each coefficient it sums the predictor times the prediction error and adds the penalty times the coefficient. For the logistic fit the prediction includes the starting log odds. The reduced fit uses just four terms.

At the minimum these sums should vanish. Across all 30 fits the largest absolute residual was approximately 1.65 × 10⁻⁹. The verifier rejects a residual of 10⁻⁶ or more. It then checks the exported scores and gates separately. A small residual verifies numerical agreement with the specified fit. It gives no assurance about future forecast performance.

## Limits

The hashes establish consistency relative to a supplied manifest. They cannot authenticate the publisher or establish that the source history was complete. The verifier cannot observe missing ticks, independently establish original publication and receipt times, prove the detector returned every eligible watch or infer a broker fill from a sampled price. It checks the reported sign draws against their summaries without refitting all 999 randomizations. It checks selected intervals and principal metrics. Supplemental analyses and the prospective map harness have separate tests.
