# Resume the SPY research

**Open this repository in Codex and say `go`.** In the original workspace the Git root is `/workspace/quant` on `main`. Read [AGENTS.md](AGENTS.md) first. The user wants the lead and 2–3 Max peers continuously debating the whole trading system during active research, with up to 10 GPT-6.3 Astra Max or xhigh subagents as capacity allows. This session exposed four slots including the lead. The config requests ten threads. Check the actual new session.

**Checkpoint — V29 finished and failed its recent test. V30 design is next.** The user requested a handoff before starting new work. The next "go" authorizes the offline research loop below. No broker session, live orders, paid purchases, external publishing or autonomous background service. The study uses US dollars and New York exchange time. Keep the account simulated.

[Interactive dashboard](artifacts/model29/report.html) · [Four-page review](artifacts/model29/review.pdf) · [Failure analysis](artifacts/model29/paired_diagnostics.md) · [Independent audit](artifacts/model29/independent/README.md) · [Frozen decision](docs/m29-lock.md) · [Reproduction](docs/m29-reproduce.md)

## First five minutes

1. Give the user a short plan. Check Git status, read the freeze and failure analysis, and run the following from the repo root. Start the Max peers in parallel. Give each the shared brief, the same evidence and access to each other's conclusions.
2. Run the read-only startup checks below. A checkout without the local data can still verify the saved results, run synthetic tests and research trade outcomes. The archive test requires the private inputs and checks all 74 decision clocks for January 2, 2025.
3. Record the agreed V30 question, the strongest contrary explanation and the first test in `docs/m30-plan.md` before running new comparisons. Continue into implementation and verification. Keep all V29 results frozen. Use new directories and log every variant tried.

```sh
git status --short --branch
git log -3 --oneline
python3 tools/resume.py
# Use the existing venv if present. For a new environment see docs/m29-reproduce.md.
. .venv/bin/activate
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PREP="$PWD/data/m29"
unset M29_TAPE
if python tools/resume.py --require-archive; then export M29_TAPE="$PREP/all.npz"; fi
python -m tools.m29_verify
python -m unittest discover -s tests -p 'test_m29*.py'
```

The startup check compares SHA-256 hashes for 890 preserved files and 1,750 private replay inputs. Missing private files put it in evidence-only mode. Investigate any changed evidence or inputs before claiming an exact replay. A successful archive replay requires no skipped archive test. No API key is needed.

## What the user wants

- Canadian IBKR user, starting with **USD 30,000**. Explore higher risk separately and show drawdowns, funding, margin and loss tails. The user wants substantial growth. There is no validated profit target or approval to send orders.
- Scalping through intraday holding periods. Aim for about 1–3 trades per day naturally. Count all eligible dates, including zero-trade dates. No daily trade quota or hard count limit. Track actual frequency, idle days, exposure and duration.
- Examine the whole system together. Include what happened on **each visit** to important levels, which nearby level mattered, how volume and candles changed, and whether price was accepted, rejected, swept or retested. Consider broader market context, ML, exits, position sizing and alternatives outside the current framing. Require evidence that extra complexity pays after costs.
- The user wants event-driven monitoring, ideally at least once a second when the market is open. Current evidence supports a minute-based SPY research model and a separate stop observer. SPY regular trading does not offer continuous 24/7 execution. Treat futures as a separate design if warranted. A futures study needs actual contracts, calendar, rolls, tick values and margin.
- Evaluate options walls and intraday changes only where reliable point-in-time data exist. The available chain experiment used lagged daily information. It cannot identify intraday dealer gamma or flow. No signal automatically pulls price toward a wall. Historical social-call projects remain separate at `/workspace/andrew-hiesinger` (priority) and `/workspace/vandy-spy` (SPY only) in the original workspace. No post enters V29.

## How the current simulation works

1. **Data.** Unadjusted SPY one-minute OHLCV, full regular XNYS sessions, bars stamped at minute start. The primary archive spans January 2, 2009 through December 18, 2026. Warm-up uses 2009–14. Development used 2015–21 and then 2022–24. The archived history lacks 23 full sessions in August 2016. Six retained dates have 113 missing minutes. Stop proposing entries at the first gap. Never filter an earlier trade using a later gap. Track alternate-source disagreements and missing premarket coverage.
2. **Market state.** The [level engine](quant/m28/structure/API.md) combines prior session and premarket extremes, previous close, opening range, confirmed swings, 20/50/200-day averages and intraday moving-average confluence. It merges nearby bands and logs volume, range, penetration, recency and prior responses. A focal level can differ from the nearest support or resistance. The [forecast](quant/m28/learning/README.md) adds returns, VWAP distance, candle shape, normalized activity, volatility and previous Cboe VIX, VIX3M, VVIX and SKEW information.
3. **Prediction.** Annual ridge fits use only completed earlier years. They estimate paired long and short stopped payoffs for 15, 45 and 90 minutes with 84 inputs. V29 uses the raw 90-minute estimate and a daily correction from prior directional errors using [lagged NQ and RTY relative to ES](quant/m28/learning/PEERS.md). Stale or missing peers and excluded roll windows contribute zero. Neither exact publication times nor all contract identities are known.
4. **Entry.** Assess every five minutes from 09:45 through 15:30 ET. A side must clear estimated round-trip costs using a reference risk of $75 now and on either of the prior two checks. The earliest confirmation is 09:50. While flat, enter at the open after a complete intervening minute. The challenger adds failed breaks of a 30-minute volume-weighted range followed by five minutes outside and five back inside, using participation thresholds. See [the precise rules](docs/m29-lock.md).
5. **Risk and exit.** The standard account uses at most 1× gross, $150 planned position risk, $300 planned daily risk and a $25,000 study floor. A volatility-based standing stop can trigger within a minute, subject to bar ambiguity and gaps. Reassess through 15:50 and exit after one qualifying opposite vote with the same delay, or at the 15:59 open. Ordinary fills include fees and one cent per share per side. Stress adds a minute and doubles the per-side penalty. Short availability is assumed. [Margin and fill limitations](docs/m29-margin.md) matter. [The event observer](docs/m29-forward.md) handles provided quotes or prints, without inferring a fill.

## Decision record

Each row starts independently with $30,000. Dollar values are simulated net of the specified costs. Drawdown is the largest intratrade marked loss from a prior peak under ordinary fills. History includes development and overlaps the recent replay. The latter was delayed until commit `08569f2` fixed V29, but earlier projects had already examined those dates. **All these years are now research data.**

| Period and policy | Full days | Trades | Per day | Net | Stress net | Drawdown |
|---|---:|---:|---:|---:|---:|---:|
| 2025 to Dec 18, 2026 · primary | 489 | 474 | 0.97 | −$1,313.17 | −$2,327.28 | $4,092.87 |
| Same dates · with failed breaks | 489 | 577 | 1.18 | −$1,898.47 | −$2,661.27 | $4,307.77 |
| 2018 to Dec 18, 2026 · primary | 2,235 | 1,877 | 0.84 | +$17,317.68 | +$13,100.46 | $4,600.40 |
| Same history · with failed breaks | 2,235 | 2,235 | 1.00 | +$24,896.40 | +$19,663.23 | $4,864.77 |

- Recent primary traded on 316 days and held a median 70 minutes. Gross $322.43 less $1,225.80 fees and $409.80 execution penalties produced the loss. The corresponding combined strategy traded on 382 days. Its extra opportunities cost $585.30 net versus primary after displacement. The paired uncertainty range includes zero. The price-only passive benchmark earned $6,896.50 recently and $51,461.76 over the longer period, with different exposure.
- The primary stop rate stayed near 49%. Winners above twice initial risk fell from 12.8% of trades in 2022–24 to 8.6% recently. Their reduced contribution explains about 75% of the decline in average net risk units. This decomposition is descriptive. It cannot establish why the distribution changed.
- Alternate full replay gave −$1,879.98 for recent primary. Irregular sampled marks gave +$396.79 ordinary and −$319.48 stressed. These are incomplete price observations, with no continuous one-second quotes. The 3× combined restart ended at $25,000.69, effectively unable to trade. More exposure can exhaust the account.
- Independent checks reconciled 24 detailed ledgers. Separate checks cover 20 displayed scenarios, 24,000 resampled paths and 42 selected paths replayed with an independent ledger. They establish numerical consistency within the assumptions. Neither V29 policy passed the predeclared gate. No strategy here qualifies for live use.

## Next milestone on “go” — V30

**Challenge the objective first.** The current system forecasts a static 90-minute payoff, then changes the holding period and capital availability using opposite signals. Determine whether estimating net outcomes under the actual management policy improves decisions, or whether the underlying signals have too little predictive value at executable prices. This is a proposed experiment. The team can replace it with a better falsifiable design after debate.

1. Have the lead and Max peers jointly reconstruct the failure. Compare signal quality before costs, stop and fill sensitivity, loss of large winners, exposure to drift, source changes, time-of-day effects, displaced opportunities and sample selection. Require competing explanations and a test that could disprove each. Resist fitting a rule to recent loss categories.
2. Compare abstention and simple cost-aware baselines with a small set of integrated policies for long, short, hold, reduce and exit. Consider conditional distributions of continuation, reversal and first stop or target arrival. Use features available at decision time and model trailing stops and staged exits with executable share counts and fees. Compare both identical entry paths and complete funded accounts. Keep a no-level control and realistic delay, liquidity, fee and feed stresses.
3. Verify inputs and release times before using new sources. Prioritize trustworthy bid/ask and trade timestamps for suspected stop errors and shorter horizons. Separate actual option snapshots from estimates based on yesterday's book. Preserve source, timezone, coverage, revision risk and validation hashes. Do not buy data or connect to IBKR.
4. Use nested, chronological whole-year evaluations, earlier-only fitting, purged overlapping labels and prior-only updates. Report the continuous 2018 onward account and independent yearly restarts, including idle dates. Count the full search, log failed alternatives and use paired time-block uncertainty. Freeze the specification, controls and gate before viewing comparison results. Reserve future observations for genuine forward evidence. Never describe previously inspected years as untouched.
5. Have a different peer reproduce fills and outcomes, review timestamp leakage, and challenge the strongest apparent result. Report plain-language findings, trades per day, risk and limitations. Preserve code, tests, data provenance, complete summaries and an updated next step even if every candidate fails.

## Files to keep

- [Replay and recovery instructions](docs/m29-reproduce.md) cover installation, private inputs, fresh outputs, independent checks and missing-data behavior.
- [V28 design](docs/m28-plan.md), [V28 freeze](docs/m28-lock.md), [V29 freeze](docs/m29-lock.md), [research archive](research/v29/README.md) and [older releases](README.md) preserve the decision history. Avoid rerunning old scratch integration scripts.
- `quant/m28/` owns tape, context, levels, learning, execution and independent checks. `quant/m29/` owns confirmation, funding, study, resampling, attribution, diagnostics, forward replay, observer and reporting. `artifacts/model28/` and `artifacts/model29/` hold the four stages, fits, proposals, daily ledgers, fills, tests and diagnostics. Older local caches are not required to resume V29.
- For the next chronological observation, restore the matching prior peer state. The history state ends on Dec 18, 2026. Advance every remaining full December session with 2026 weights before any 2027 switch. `history/next.json` contains provisional weights. Do not silently skip dates.
