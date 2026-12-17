# S&P 500 study 02 · Frozen research design

**Question.** Does a failed break of yesterday's range followed by a high-volume move away and a successful retest predict a large enough three-minute move to pay for trading SPY? The theory is that a failed break can trap participants on the wrong side while new orders defend the reclaim. OHLCV can show the price path. It cannot show whose stops executed, whether the flow was aggressive or what caused a reversal.

This study makes one decision on the prior-session rule. Other rows help diagnose the rule and cannot replace it. Strategy design preceded the first return calculation. No data-dependent threshold search. The earlier Nasdaq study saw the same macroeconomic years. Separate instrument and holdout dates do not imply independent market regimes.

## Dates, data and controls

Use US Eastern minute **start** labels and full 09:30–16:00 XNYS calendar sessions only. SPY is the instrument. Take 2009 as warmup, 2010–19 for development and 2020–22 for validation including a prospective power calculation. Use 2023–25 once for the final assessment. All dollar figures are USD. Keep the current session's future prices and volumes out of the decision path.

Use one prior completed full session for the previous high and low and the preceding 20 full sessions for each same-clock volume rank. Reject uncertain history, including duplicate, missing and malformed minutes. Do not construct synthetic data. Log exclusions. A shortened session does not replace a full session. The execution layer flags any missing fill or exit. Each scheduled full test date is included, including cash days. An unresolved trade blocks promotion.

- SPY minute input SHA-256 is `371ed38b698322bd0119f2de34a984da524145b356c4dc8578dedc4db9406dc8`.
- Three-second ES input SHA-256 is `0b5617f4a10fddc59dc3e5ce7c72c26e337eb090c0ea99edfbf17ab1636015ca`.
- First unknown outcome to reserve is 3 January 2023. December 2026 fees are fixed scenario assumptions outside the sample.

## Fixed rule

Each side gets one attempt per day. For a long consider yesterday's low. Reverse every comparison for shorts at the high. Eligible breach bars start by 15:45 ET. Reject a bar crossing both levels. Do not rearm an extreme after any first breach, including an opening gap or failed close.

1. **Sweep and reclaim.** The first bar trading at least one cent below the level must open on or above it and close strictly above it. Mark its high as the trigger. The sweep low is the invalidation level.
2. **Push.** Over the next three completed minutes, take the first close through the trigger. Require an up candle and volume in the top quartile versus the prior 20 full sessions at the identical Eastern minute. Rank = the proportion of earlier volumes less than or equal to this one. Never wait for a second, higher-volume break.
3. **Retest.** On the next five completed bars the first touch of the trigger must open strictly above it, trade at or below it and close strictly above it. A failed first touch ends the attempt. A breach of the sweep low invalidates any pending setup even if the same candle would otherwise confirm.
4. **Execution.** With the retest minute labelled t, the signal is known at t+1. Wait through one complete minute. Enter at the t+2 open and exit at t+5 open, regardless of intervening prices. A later move during the wait cannot cancel a signal. One 100-share position at a time, no pyramiding, earliest confirmation wins, skip opposing simultaneous signals. No intrabar barriers or hypothetical queue priority. Reject late signals without sufficient scheduled time.

Simulate one adverse cent per share per fill, plus USD 1 per order on 100 shares, USD 0.02 per sale as a fee reserve, CAT at USD 0.000003 per share on both sides and a fixed SEC scenario of USD 20.60 per million of sale value. Use actual reference prices even at sub-cent precision. Round round-trip cash flows to cents. Require a second test with two cents per fill. Short availability, financing, actual commissions and exchange restrictions remain uncertain. This exposure is a unit comparison, not a recommended account size.

## Measurements

Compare the full primary rule with the same first breach alone, reclaim, push, high-volume push without retest, retest without volume, and a one-bar extra delay. Show an independent opening-range benchmark using the completed first 30 minutes as fixed levels after 10:00. Also show an activity diagnostic using nonoverlapping 30-minute ranges, each valid for first breaches in the following half hour. A confirmed signal carries forward within its original time limits. No pooling of these P&Ls.

For each held-out trade, subtract the mean gross move from other sessions of the same month at the same clock time and direction to measure excess over drift. This is an ex-post comparison only. Estimate two-sided 95% intervals on mean daily net and paired excess using 10,000 intact calendar-month resamples. Include zero sessions. Estimate a rough minimum detectable effect from validation before scoring test data. Require at least 50 trades, 18 active months, complete accounting, both lower bounds above zero, all three years profitable and positive stressed net. If support or accounting is insufficient the verdict is inconclusive. Any other failure rejects. A pass would warrant a prospective paper trial only.

Separately compare six nested ridge models on identical first-breach rows for prior and opening levels. Fix the landmark at the close of breach+8, project the return from breach+10 open to breach+13 open, and test whether reclaim, push, volume, retest and one interaction improve forecast error beyond baseline context. Train only on development. Use paired calendar blocks for uncertainty. These conditional associations do not establish causation.

Finally, use the same trade times on independent ES price snapshots to estimate unit economics. Take the first print at or after each scheduled time within six seconds. Exclude stale pairs and disclose coverage. Use one tick per side and fees per side of USD 2.24 on one ES or USD 0.61 on one MES with ES as a proxy. Multipliers are USD 50 and USD 5 per point. Include an extra-tick sensitivity. These calculations contain no quoted spread or executable MES price. Do not select the instrument from test returns.

## Source checks added before any outcome measurement

Inspecting the archive revealed outlying prints, so retain the unaltered baseline and add one diagnostic. Omit a primary trade if the previous full day, or today's bars through confirmation, contain a wick over 1% beyond both open and close. There is no statistical inference on this subset. Flag prior-day extremes and setup bars in the audit. Compare the same reference times to independent SPY snapshots, on the same six-second window as ES. Reject a snapshot repeated without a change for at least 60 seconds. Keep counts of missing and stale pairs. Report observed SPY-only and paired SPY net in that comparison to prevent a missing-session advantage. All extra data checks are diagnostics only.
