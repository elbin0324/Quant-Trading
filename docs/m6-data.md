# Model 6 · How quickly does order flow show up in ES prices?

Most of the midpoint change associated with order flow imbalance (OFI) on one ES evening **had already happened by the time we could measure it**. On 4,055 eligible observations the midpoint moved 0.542 ticks in the direction of OFI during the measurement second, 0.013 in the next second and 0.001 in the second after that. The two displayed half-spreads at the ends of that last second averaged 1.165 ticks.

This [offline check](../tools/m6_micro.py) uses two short ES samples. It measures all eligible seconds independently of the [Model 6 plans](m6-plan.md). It never opens a model ledger, changes a forecast or estimates a fill. The results cannot establish what would happen on MES or at a particular price level.

## Which observations are available?

| Private input | Coverage in UTC | What we can measure |
| --- | --- | --- |
| [ESZ5 MBP-10](https://raw.githubusercontent.com/chauhraj/Backtester/b1d8cef9e8eeb46b284decc34acc83e29b6ecca0/test/test_data/ES-glbx-20251105.mbp-10-sample.csv.zst) | Nov 5, 2025, 00:00 to 01:12:34 | 262,514 completed book updates and 13,355 prints. All three measures below. |
| [ES.n.0 TBBO](https://raw.githubusercontent.com/Square-Kettle/SweTakeHome/209b9afd2fd246c6885ac0969e569ae2ae8204b5/sample_data/raw/GLBX.MDP3__ES.n.0__continuous__tbbo__20231201T083000Z__20231208T150100Z__5c52ef00e5af12cafc193ab85a679273976d5707b44deef58fff2bf208c84150.dbn.zst) | Dec 1, 2023, 08:30 to Dec 8, 15:00:59 | 2,196,589 prints with the best bid, ask and sizes immediately **before** the trade. Signed volume and queue imbalance only. |

Both pinned files responded to anonymous requests. Public access establishes neither exchange provenance nor permission to redistribute. Use only if authorized and keep them private. Neither file is included. The [MBP-10 validation](m5-book.md) selects instrument 294973 and removes replay records. The [TBBO schema](https://databento.com/docs/schemas/tbbo) omits changes between trades. The pinned [DBN](https://databento.com/docs/conventions/databento-binary-encoding) v1 file uses instrument 314863 throughout, under a continuous symbol. Six prints have both an unidentified side and a crossed quote. Exclude those prints and their six entire receipt seconds from the respective calculations. Check both files for the expected schema, nondecreasing receipt time, quarter-point prices and positive sizes.

The [Kaggle MES catalog](https://www.kaggle.com/api/v1/datasets/list?search=MES%20futures) returned a minute export and an NQ order book. A [CME depth archive](https://huggingface.co/datasets/yakdoli/cme-databento-mbp10) requires approval. The [paired ES and MES seconds](m3-sources.md) provide transactions. I found no free, verifiable MES feed with synchronized trades and bid/ask updates through the study. The [recorder](m4-capture.md) can collect MES quotes with sizes and separate ES Last trades prospectively.

## What the measurements mean

Take the last quote received in each UTC second [t−1, t), preserving file order for ties. Exclude the final unfinished second. Use the provider's receipt timestamp in nanoseconds, which can precede the user's receipt. Never carry a quote through a missing second. Require quotes at both t−1 and t. Prices and changes below use quarter-point ticks.

- **Queue imbalance** equals (bid size − ask size) / (bid size + ask size) at t. A positive sign means more displayed contracts at the best bid.
- **Signed volume** sums buyer-initiated contracts minus seller-initiated contracts received in that second. Use the reported aggressor side, B for buy and A for sell.
- **OFI** sums changes in displayed demand minus changes in displayed supply over all completed events in the second. At the bid use new size on a price increase, negative old size on a decrease and new minus old size at an unchanged price. At the ask use new size on a price decrease, negative old size on an increase and new minus old size otherwise. Subtract that ask contribution. This includes additions, cancellations and trading. A trade can deplete the book, so adding its signed volume again would double count it.

[Cont, Kukanov and Stoikov](https://arxiv.org/abs/1011.6402) related OFI to price changes **during the same interval** in 50 US stocks. [Gould and Bonart](https://arxiv.org/abs/1512.03492) used queue imbalance to predict the direction of the next midpoint change in ten Nasdaq stocks. The next change can occur before an order arrives. Neither study establishes a delayed, executable ES return.

## The clock changes the answer

For each measure, orient all changes by its sign at t. Skip a zero reading and retain a zero price change. Require a quote in every intervening second through t + delay + 1. The table uses a one-second delay and averages over the same complete windows within each row. The first two columns count nonzero readings before and after checking future coverage.

| Sample and measure | Active | Compared | t−1 to t | t to t+1 | t+1 to t+2 | Two half-spreads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ESZ5 queue | 4,064 | 4,026 | −0.192 | +0.137 | +0.016 | 1.164 |
| ESZ5 signed volume | 2,923 | 2,897 | +0.530 | −0.012 | +0.004 | 1.161 |
| ESZ5 OFI | 4,093 | 4,055 | +0.542 | +0.013 | +0.001 | 1.165 |
| ES.n.0 queue | 138,344 | 95,043 | −0.274 | +0.231 | +0.004 | 1.003 |
| ES.n.0 signed volume | 134,802 | 92,627 | +0.268 | +0.054 | +0.005 | 1.003 |

The displayed crossing cost equals half the spread at each delayed endpoint, added together. Subtracting it from the oriented midpoint change gives the later bid minus earlier ask for positive readings and the earlier bid minus later ask for negative readings. No fees, order sizes, queue position or realized slippage enter this arithmetic. The tool also gives the change in the relevant entry quote over the delay, with a positive number indicating a worse price.

With the plan's **six-second delay**, 3,968 ESZ5 OFI windows remained. The midpoint moved +0.0086 ticks from t+6 to t+7 against 1.1633 ticks of two half-spreads. The 95th percentile adverse change in the entry quote from t to t+6 was three ticks. For the 62,393 remaining ES.n.0 queue windows the corresponding move was +0.0002 ticks against 1.0032. These are one-second comparisons at a later time. They say little about a ten-minute exit.

There were 4,335 observed seconds on MBP-10 and 203,284 on TBBO. The median ages of their last receipts were 68 and 293 ms respectively. A TBBO quote can already have changed because of its associated trade. The next recorded quote may reflect that same trade's effect. Restricting TBBO to 09:30–16:00 Eastern, including only the available portion of December 8, left 77,719 one-second-delay queue windows with +0.224 ticks immediately and +0.003 after the delay. Missing intervals favor active periods, windows overlap and the samples span different sessions and years. Treat the counts as dependent observations. Future coverage is only known in retrospect.

## How much traded beyond the displayed price?

For each classified print take trade price minus pre-trade ask on buys and pre-trade bid minus trade price on sells. Include all classified prints in this separate calculation, even outside complete windows. The last column averages over **all** their contracts including zero differences.

| Sample | Prints beyond touch / classified | Contracts beyond touch / classified | Mean excess ticks |
| --- | ---: | ---: | ---: |
| ESZ5 | 527 / 13,355 | 2,977 / 32,573 | 0.1272 |
| ES.n.0 | 13,148 / 2,196,583 | 181,098 / 8,998,818 | 0.0444 |

One aggressive order can trade at multiple prices. These prints do not tell us how a hypothetical one-contract order would execute.

## Can an options chain identify dealers' positions?

[Cboe's analysis of SPX options expiring that day](https://www.cboe.com/insights/posts/volatility-insights-evaluating-the-market-impact-of-spx-0-dte-options/) uses participant type, buy or sell, and opening or closing status to track net market-maker positions by strike. In its August 15 example over 100,000 puts traded at 4440, leaving market makers short about 3,000. Positions in other expiries and products can offset that risk. [Public gamma estimates and volatility surfaces](https://www.kaggle.com/api/v1/datasets/list?search=SPX%20gamma) do not supply that transaction history. A change in the gamma computed from yesterday's open interest can arise from the underlying price, volatility or time passing with no change in inventory. Keep the SPY put strike experiment separate from claims about SPX dealer hedging.

## Reproduce privately

From the project root use Python 3.11 or newer. Each command reads a single file and prints aggregate JSON. The first two paths stand for the exact pinned files above. The third is optional and uses an existing, offline recorder CSV.

```sh
python -m pip install -e '.[research,archive]'
python -m tools.m6_micro --book /private/ES-glbx-20251105.mbp-10-sample.csv.zst
python -m tools.m6_micro --tbbo /private/GLBX.MDP3__ES.n.0__continuous__tbbo__20231201T083000Z__20231208T150100Z__5c52ef00e5af12cafc193ab85a679273976d5707b44deef58fff2bf208c84150.dbn.zst
python -m tools.m6_micro --capture /private/mes-es.csv
python -m unittest tests.test_m6_micro
```

| File | Required SHA-256 |
| --- | --- |
| MBP-10 | `ae1263ad15ab64a50b40a318c7f75685fe7ff3fb2660fac245b1d3627a39c877` |
| TBBO | `28fc7f9236431e3d205d87a98e358134d5618d3a49083b6afbbfce7d6a7743be` |

The recorder path reuses [the capture validator](../quant/m4_quotes.py), takes local MES receipt times, and drops seconds containing an MES update with wire time outside [t−3, t]. Use one uninterrupted file per run. The broker can consolidate updates, so OFI here measures only the visible changes. ES Last lacks aggressor side and contributes only a row count. There is no network connection. Only synthetic recorder rows were tested. No MES results are implied.
