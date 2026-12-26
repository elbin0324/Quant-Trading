# Four-stock comparison

The walk-forward rule had a smaller drawdown than buying and holding in all four examples. It earned a higher cumulative return in two. **The result depends on the stock and the test period.** These four companies were chosen from a small historical sample of surviving stocks, and the period includes the financial crisis.

## Matched results

All accounts start at the June 7, 2007 open, end at the March 1, 2013 close, and cover 1,444 sessions. Returns below are cumulative after modeled commissions and slippage. Each cell represents a separate account.

| Stock | SMA 20 / 100 | Breakout 55 / 20 | Walk-forward SMA | Buy and hold |
| --- | ---: | ---: | ---: | ---: |
| AAPL | +227.47% | +136.45% | +216.46% | +249.38% |
| GOOG | +47.77% | +31.25% | +97.69% | +55.06% |
| IBM | +75.55% | +8.76% | +57.15% | +119.08% |
| MSFT | +31.15% | +23.75% | +53.82% | +6.15% |

The walk-forward rule spends part of the time in cash. Compare the reduction in peak-to-trough losses with exposure, including the risk of missing rallies.

| Stock | Walk-forward drawdown | Buy-and-hold drawdown | Invested closes | Walk-forward lead over 252 sessions |
| --- | ---: | ---: | ---: | ---: |
| AAPL | −50.45% | −60.87% | 78.39% | 304 of 1,193 windows |
| GOOG | −31.97% | −65.29% | 57.13% | 490 of 1,193 windows |
| IBM | −27.69% | −44.28% | 77.42% | 226 of 1,193 windows |
| MSFT | −18.97% | −57.94% | 53.32% | 726 of 1,193 windows |

A lead means the strategy earned at least one basis point more over that window. Adjacent windows share 251 of 252 observations. These counts describe the historical path and do not estimate independent odds of winning.

## Sensitivity to execution costs

The table holds the original walk-forward decisions fixed, then recalculates available cash, order size and execution under each assumption.

| Stock | No costs | 1 bp fee and 2 bp slippage | 2 bp fee and 4 bp slippage |
| --- | ---: | ---: | ---: |
| AAPL | +218.75% | +216.46% | +214.19% |
| GOOG | +101.22% | +97.69% | +94.23% |
| IBM | +58.81% | +57.15% | +55.51% |
| MSFT | +55.54% | +53.82% | +52.13% |

## How sensitive is the gap to the historical sample?

The walk-forward strategy beat holding on GOOG and MSFT over the full test period. The historical data also support paths where it trails both. Every range below crosses zero. These results give little reason to assume a stable return advantage.

All figures below are **percentage points of annualized return**. The observed gap is the strategy's geometric annualized return minus the benchmark's. The other columns show the 2.5th and 97.5th percentiles of simulated gaps.

| Stock | Observed | 5-session blocks | 20-session blocks | 60-session blocks |
| --- | ---: | ---: | ---: | ---: |
| AAPL | −2.13 | −29.13 to +19.20 | −28.45 to +20.97 | −29.91 to +22.13 |
| GOOG | +4.67 | −20.73 to +24.12 | −18.57 to +23.94 | −19.83 to +26.53 |
| IBM | −6.46 | −21.10 to +5.94 | −18.60 to +4.97 | −18.42 to +5.18 |
| MSFT | +6.76 | −11.84 to +23.58 | −8.67 to +20.64 | −8.18 to +20.29 |

The circular block bootstrap samples consecutive pairs of net daily strategy and benchmark returns with replacement. Both legs use the same dates in each draw. Blocks can wrap from the last observation to the first. The final block is truncated to keep 1,444 sessions per draw. Each block length uses 2,000 draws with seed 42.

The method preserves short-term dependence within blocks. It conditions on the realized decisions, costs and companies. It does not refit strategies, correct for selection across many ideas, or model unseen market regimes. Use the ranges to assess sensitivity to historical sampling. They cannot predict the next period.

## Reproduce the study

From the repository root, use a clean local `data/` folder. The extraction script preserves existing files. Skip any extraction command already run with this sample version.

```sh
python -m pip install bokeh_sampledata==2026.3
python examples/historical.py AAPL
python examples/historical.py GOOG
python examples/historical.py IBM
python examples/historical.py MSFT
python -m quant_trading compare data/AAPL.csv data/GOOG.csv data/IBM.csv data/MSFT.csv --adjust
```

Open `runs/compare/index.html` and follow any rule to inspect its fills, costs and daily equity curve. The corresponding `comparison.csv` contains unrounded return fractions. File order determines the numbered subfolders.

The source is the [Bokeh sample data distribution](https://pypi.org/project/bokeh-sampledata/2026.3/), which includes archived [Quandl WIKI prices](https://data.nasdaq.com/databases/WIKIP). GOOG is the pre-2014 Google series. The fifth sample, FB, has only 196 bars. It cannot provide the minimum 705 sessions for this experiment.

1. Align the four histories from August 19, 2004 through March 1, 2013. They share 2,148 sessions. The loader checks that the dates match, including the training period.
2. Scale each day's open by its adjusted close divided by raw close. Use adjusted closes for signals and marking open positions.
3. Use 200 sessions for indicator history and the next 504 for the first selection. Refit each 126 sessions, choosing among 5/20, 10/50, 20/100 and 50/200 simple moving averages by trailing net Sharpe.
4. Start each account with 100,000 cash on the first test open. Allow fractional shares, use 100% of cash on entry, and charge costs per side. Annualize Sharpe at 252 sessions and assume cash earns zero.
5. Keep the final position marked to the closing price. The fixed SMA and breakout controls trade over exactly the same dates as walk-forward and buy-and-hold.

An MSFT-only run uses a longer history and a different starting date. The [README example](../README.md#reproduce-a-historical-check) shows that separate result. Comparing those two runs illustrates sensitivity to sample selection. The example uses historical adjusted prices and simplified fills. It cannot establish that any rule will work in another market or period.
