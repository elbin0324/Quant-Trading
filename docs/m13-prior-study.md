# Model 13 · A second forecast changed five trades

**The blend lost $4,603.65 after costs.** It improved on the original simulation by $510, all from five reversals across four months. On the four that helped, the new long score cleared the 50% decision boundary by less than 0.05 percentage point. The stressed account lost $9,974.71.

We [specified this exploratory comparison](m13-prior-plan.md) after seeing the [primary results](m13-results.md). The [second estimate](m13-prior.md) learned from a [half-hour sample](m13-grid.md) independent of the reaction detector. Both models used the same historical ES feed. Average their estimated long shares equally and keep the original choice on a tie. Retain every original activity approval, score priority, stop rule and account limit.

## Where did the $510 come from?

Only seven of 4,047 approved proposals changed direction. Five of those reached the ordinary account. All five changed from short to long. The table shows every affected entry at ordinary delays. Each side could stop at a different time. The score estimates a share of the magnitude of the difference between two protected outcomes, so 50% is a direction boundary and gives no assurance of covering costs.

| Session | Entry ET | Long score after blending | Original short net | New long net | Change |
|---|---|---:|---:|---:|---:|
| July 26, 2024 | 13:38:15 | 50.3573% | +$45.03 | −$52.47 | −$97.50 |
| May 23, 2025 | 10:11:14 | 50.0469% | −$113.72 | +$35.03 | +$148.75 |
| Feb 4, 2026 | 14:34:32 | 50.0209% | −$103.72 | +$145.03 | +$248.75 |
| Feb 17, 2026 | 11:57:34 | 50.0418% | −$109.97 | −$106.22 | +$3.75 |
| Nov 13, 2026 | 12:40:54 | 50.0316% | −$106.22 | +$100.03 | +$206.25 |

Across all 2,670 original ordinary trades, the blend improved the average net by $0.19 [−$0.04, +$0.49] versus the original, $0.21 [−$2.52, +$2.96] versus buying every entry and $3.58 [−$0.08, +$7.29] versus following the reaction. Before account constraints, the average improvement over V13 was $0.09 [−$0.07, +$0.29] per approval. Those opportunities can overlap.

## What changed when the accounts could take different trades?

| Continuous $30,000 simulation | Trades | Dates with 1–3 | Gross | Costs | Net | Change vs original per scheduled date, 95% interval |
|---|---:|---:|---:|---:|---:|---:|
| Ordinary | 2,670 | 1,067 of 1,482 | +$5,328.75 | $9,932.40 | −$4,603.65 | +$0.34 [−$0.07, +$0.89] |
| Stress | 1,968 | 805 of 1,482 | +$2,266.25 | $12,240.96 | −$9,974.71 | +$0.01 [−$0.20, +$0.28] |

The ordinary simulation took exactly the same entries. It traded 916 times during 2025–26, including one to three trades on 335 of 484 scheduled dates, and lost $1,831.27 over that span. Only 2021 was profitable in either scenario.

Under stress only two original positions changed side, improving net by $51.25. The independently simulated account gained another $48.72 by missing a losing entry but lost $82.47 on its replacement. The total improvement was $17.50. After the June 2, 2025 session the account had $20,025.29 left. Even the smallest planned risk of $46.22 could no longer fit above the $20,000 reserve.

The blend met the [ordinary activity test](m13-plan.md) and failed both financial tests. Five changes provide little evidence that adding this forecast helps. The original study remains the primary comparison.

## Replay

With the research dependencies installed, run `python -m unittest tests.test_m13_prior_study` and `python -m tools.m13_prior_study`. The [replay](../tools/m13_prior_study.py) joins [prior scores](../artifacts/model13/prior.csv.gz) to offers by session, original contact, approach, stage and decision second. It checks the blend, reads the primary ledger and calendar, then writes [the new ledger](../artifacts/model13/prior-ledger.csv.gz) and [fixed and rerouted comparisons](../artifacts/model13/prior-study.json). The new ledger retains the label `model` in its own file.

The intervals use [paired whole-month draws](m13-challenge.md) across scheduled dates, including idle dates for account comparisons. They describe the historical forecasts and omit selection and refitting uncertainty. Neither simulation establishes real MES execution quality.
