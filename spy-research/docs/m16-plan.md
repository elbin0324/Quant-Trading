# V16 · Can we anticipate a rejection before committing?

Protocol fixed after V15 and before any V16 forecasts or account replays. This is an exploratory comparison within a repeatedly examined archive. Reconstruct this protocol from the Git history before reading results.

## Design debate

The architecture group raised two alternatives to V15. The exposure to rejection could reflect information missing at first contact, or the trade may give a correct call too little room to pay costs. The measurement group pointed out that changing both simultaneously would confound them. We will compare like-for-like predictions on the original paths, extend the clock while keeping the barriers, then move only the favorable target and finally refit the model for that payoff. A change to the exits can change the next available opportunity. We need both same-entry comparisons and separate accounts.

The old secondary model selected only continuation trades. A large share of loss dollars from rejections is mechanical. Test a rejection screen on the old approvals, train on all eligible earlier events and include foregone winners. Do not use the 529 historical approvals as a training set or select a cutoff to optimize those trades.

## Scope and models

Use every [V15 first visit](m15-learn-plan.md) with both barriers still open, including training history from 2020. Use prior years to fit once each January and score 2021 through December 11, 2026. Use the same 1,482 dates even if no observations qualify. Keep all eligible sessions including overnight. No minimum or maximum trade count. Keep newer and one-second data separate.

At the visit freeze the original level P, approach d, reversal H and B = H/2 rounded upward to a quarter point. Compare three information sets on exactly the same observations.

1. **Geometry** uses V15's 11 clipped approach, distance, volatility and clock variables.
2. **Structure** adds 18 ES inputs. Use oriented body and wick behavior over trailing 1, 5 and 15 minutes, compression, overlap, five-minute range, prior test coverage, counts and reaction quality strictly before the attack, confluence, forward and backward room and round-number proximity. Use at most 90 minutes for prior tests.
3. **Full** adds 10 inputs covering lagged NQ and RTY relative performance, lagged cash-hours VIX easing and completed-bar volume surge, pressure and change. Impose a six-second embargo on peer inputs and two seconds after minute end for completed volume. Treat unavailable fields as neutral and report coverage separately. No external options maps or public trading calls.

Fit histogram gradient boosting with 32 rounds, depth 2, four leaves, learning rate 0.05, minimum leaf 200, 63 bins, L2 penalty 100, no early stopping, seed 16026. No model or threshold search. Predict ordinary gross USD using squared loss scaled by $5B. On the early path the response is gross following d. For the asymmetric wide path use two models for the average of following and fading and half their difference. Multiply estimates back by $5B to get common C and directional D, respectively. C is identically zero on the early path. Skip training rows with unpriced or canceled orders for cash targets. Predict the chance of rejection by ten minutes with a separate binary log-loss fit, known expiries and breaks counted as zero. Omit only unknown outcomes for this fit.

## Exits, decisions and money

* **Early** uses V15 execution unchanged. Either B barrier or ten minutes from contact, whichever starts settlement first.
* **Bridge** uses the same two B barriers with 30 minutes from contact.
* **Wide** uses the same adverse B barrier with favorable target one H from the pivot and 30 minutes. Forward and reverse have independent exits. The bridge isolates time before asking about target width.

Enter at the first eligible mark at least six seconds after contact. A sampled crossing sets the exit clock at the earlier of crossing plus six seconds or the time limit. Charge committed orders even on a simultaneous settlement. Apply V15 interruption rules. Assume $3.72 round trip. Stress keeps the same approvals and uses twelve seconds and $6.22. One MES at $5 per point on sampled ES marks. Start each account at $30,000, one position at a time. Keep a $20,000 floor, $120 planned per order limit and $300 plus session net remaining. Plan from contact to the adverse barrier plus costs. Exact priority is earliest timestamp then higher predicted gross then lower d. Face gap exits, unknown settlements and their consequences as in V15. No deployment with unpriced orders.

Trade the more valuable side only if C + |D| exceeds $3.72 by more than 1e−12 and D is nonzero. Follow d if D is positive. Run both early and wide independently for each feature set. Additionally replay V15 secondary unchanged on early, bridge and wide, with a fourth account that keeps its early rules but skips a trade when full rejection probability exceeds the geometry-only estimate by more than 1e−12. No tuning on the approval subset. As a diagnostic measure overlap with the full model's own predicted follow gross above cost.

## Judgement

The primary comparison is full versus geometry on **early**. Test paired squared errors on gross dollars, then net per scheduled session of both funded accounts and versus V15. Report Brier errors and cash lost or saved by the veto as separate diagnostics. The later horizon and all nested comparisons are secondary. Report 2025 onward and the period after regular volume coverage stops in August 2026. Use paired 5,000 whole-calendar-month draws with seed 4017 and 95% percentile intervals. These hold fits fixed and cannot correct for archive reuse. Do not select a replacement on the basis of a favorable secondary result.

Keep the [V15 validation criteria](m15-plan.md). Require positive net with both delays, positive net without the two strongest dates, four profitable years, positive lower interval bounds and complete fills. Measure one to three trades on a majority of scheduled dates and an average between one and three, full and recent, without imposing a quota. Even a pass on this archive needs fresh synchronized executable data and independent testing.
