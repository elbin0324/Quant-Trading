# V17 · Does training in dollars change the conclusion?

We chose this single sensitivity after seeing that 225 of 463 breadth approvals used the twenty-point stop cap, including all 42 from 2025 onward. It is a follow-up on previously examined data. It cannot validate a strategy independently.

## Change only the loss weights

Compare the [registered V17](m17-plan.md) cash ES and breadth models to the same two models trained with one alternate set of weights. In each January fit, compute w = stop points squared divided by the arithmetic mean of stop points squared over the ordinary paired, priced, noncanceled cash training rows. Give both C and D squared errors that weight. As their targets are in units of five dollars times stop points, this makes the data loss proportional to summed squared dollar errors. The weights average one within each fit.

Keep signed features, original **unweighted** centering of absolute inputs, old training rows and windows, penalty 1,600 on every coefficient, missing ETF zeros in training and the exact refitted ES fallback for missing coverage at evaluation. Use the same decision rule, thresholds, delays, position, reserve, daily loss allowance and scheduled dates. No new features, parameter or threshold search, date exclusions or all-hours refit.

## Interpret the paired comparison

Primary comparison is reweighted breadth minus original breadth on identical cash clocks and on their separately funded accounts. Show the equivalent ES comparison as a control. Report the change in paired two-side gross dollar mean squared error, common and directional components, approvals, participation at the stop cap, and net per scheduled date. Include ordinary and stressed execution for the full archive and 2025 onward. Use the same 5,000 paired month resamples and seed 4017 as V17.

Show how much training weight lands on capped observations and the effective row count (sum of weights squared as a total, divided by the sum of individual squared weights). This is a concentration measure. It does not count independent observations. The change can emphasize volatile episodes and alter the penalty's effect through the weighted feature matrix. Improvement would require lower paired dollar error and stronger stressed daily net to support the weighting explanation. Keep the original V17 criteria for readiness. No automatic promotion or second weight choice.
